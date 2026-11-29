# Воспроизведение стенда

## Виртуальная машина

Стенд развёрнут отдельной Ubuntu VM через QEMU/KVM на существующем сервере. Скрипт `vm/start.sh` ожидает свой рабочий каталог, Docker, доступ к `/dev/kvm`, публичный ключ `admin.pub` для гостевой SSH и файлы `vm/Dockerfile` и `vm/user-data.yaml`. Для нового стенда поместите эти три файла рядом и запустите `bash start.sh` на хосте. Приватный ключ остаётся у оператора. Cloud-init создаёт администратора `labadmin` и отдельного пользователя агента `labagent` с UID 10001 и заблокированным паролем. QEMU NAT, Docker и Ollama не требуют домена.

Вход в гостя с локальной машины проходит через существующий SSH хоста, затем SSH гостя. Пример фрагмента отдельного SSH-конфига:

```sshconfig
Host webpython-lab2
  HostName webpython-lab2
  User labadmin
  IdentityFile ~/.ssh/<ключ-гостевой-VM>
  IdentitiesOnly yes
  ProxyCommand ssh -p 2222 sergey@triadmind.ru "docker exec -i webpython-lab2-vm bash -c 'exec 3<>/dev/tcp/127.0.0.1/2222; cat <&3 & cat >&3'"
```

На использованном Mac рабочий конфиг сохранён по пути `~/.ssh/webpython-lab2/ssh_config`. Для входа можно выполнить `ssh -F ~/.ssh/webpython-lab2/ssh_config webpython-lab2`. При первом открытии другого стенда сверяют отпечаток SSH-ключа гостя с выводом cloud-init на консоли. Внутри гостя проверяют `cloud-init status --long`, `sudo docker run --rm hello-world`, `sudo sshd -T` и `sudo ufw status verbose`.

## Hermes и Ollama

Команды в каталоге с `compose.yaml` выполняет оператор гостевой VM. Конфиг, память, навыки, скрипты, сессии и журналы Hermes монтируются из `/var/lib/webpython-lab2/hermes` в `/opt/data`. Модели лежат отдельно. Bootstrap:

```bash
sudo install -d -m700 -o labagent -g labagent \
  /var/lib/webpython-lab2/models \
  /var/lib/webpython-lab2/hermes/{home,workspace,scripts,skills,skills/release-watch,memories}
sudo install -m600 -o labagent -g labagent hermes/config.yaml /var/lib/webpython-lab2/hermes/
sudo install -m600 -o labagent -g labagent hermes/memories/*.md /var/lib/webpython-lab2/hermes/memories/
sudo install -m600 -o labagent -g labagent ../P2/release-watch/SKILL.md /var/lib/webpython-lab2/hermes/skills/release-watch/
sudo install -m700 -o labagent -g labagent ../P2/release-watch/pypi_snapshot.py /var/lib/webpython-lab2/hermes/scripts/
sudo install -m644 hermes-logrotate.conf /etc/logrotate.d/webpython-lab2-hermes
```

Для Telegram создают отдельного бота через BotFather. `telegram-setup.py` получает токен скрытым вводом, сопоставляет одноразовое сообщение с ID владельца и записывает два параметра в закрытый файл на хосте. До запуска gateway установите этот файл в `/var/lib/webpython-lab2/hermes/.env` гостя с владельцем `labagent` и режимом `600`. Указывается один ID в `TELEGRAM_ALLOWED_USERS`. Политика общего доступа остаётся выключенной. В Compose указан резервный IP Telegram, который на стенде использовали после тайм-аута стандартного маршрута. TLS проверяется по исходному имени.

Для выбранного локального Ollama используется модель без облачной авторизации. `Modelfile` задаёт окно, температуру и число потоков. После запуска Ollama и загрузки модели команды настройки Hermes выполняются в контейнере с тем же bind mount, который подключается к шлюзу.

```bash
(cd ollama && sudo bash build-cpu.sh)
sudo docker compose up -d ollama
sudo docker compose exec -T ollama ollama pull qwen3.5:0.8b-q8_0
sudo docker compose exec -T ollama sh -c 'cat > /tmp/LabModelfile' < Modelfile
sudo docker compose exec -T ollama ollama create lab-qwen35 -f /tmp/LabModelfile
sudo docker compose run --rm --no-deps hermes setup terminal
sudo docker compose up -d hermes
sudo docker compose logs --tail=80 hermes
```

Выбор конфигурации в мастере сверяют с сохранённым файлом. Для показа владельца, модели и точки монтирования подходят `docker compose exec -T hermes id`, `docker compose exec -T ollama ollama ps` после запроса и выборочный `docker inspect`. Вывод окружения с ботом содержит секреты и в отчёт не попадает.

## Планировщик

Команда для короткого приёмочного эксперимента либо для его повтора:

```bash
sudo docker compose exec -T hermes /opt/hermes/.venv/bin/hermes cron create 'every 1m' \
  --name pypi-stack-snapshot --no-agent --script pypi_snapshot.py --deliver local --repeat 3
```

Дождитесь трёх запусков от gateway. Сравните результаты в `/opt/data/cron/output/` с `/opt/data/pypi-runs/`. По завершении серии проверьте `hermes cron list`. Если ежедневная задача ещё не создана, настройте её в том же контейнере.

```bash
sudo docker compose exec -T hermes /opt/hermes/.venv/bin/hermes cron create '0 9 * * *' \
  --name pypi-stack-snapshot-daily --timezone Europe/Moscow --catch-up off \
  --no-agent --script pypi_snapshot.py --deliver local
```

Для временной остановки используйте `hermes cron pause <id>`.

Драйвер Docker `json-file` ограничивает журналы каждого контейнера тремя файлами по 5 МБ. Для файловых журналов Hermes гостевая служба logrotate проверяет ротацию ежедневно. Архивы сжимаются, лимит архива — 7 файлов, возраст при ротации — до 7 дней. Логи краткого эксперимента скопированы в папки доказательств.
