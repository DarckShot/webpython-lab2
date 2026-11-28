#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")/.."
pandoc 'Ход работы/report.md' 'Ход работы/results.md' T4/analysis.md T4/protocol.md \
  P2/README.md P2/measurements.md 'Ход работы/appendix.md' \
  --toc --toc-depth=2 --number-sections --pdf-engine=xelatex \
  -V papersize=a4 -V geometry:margin=21mm -V mainfont='PT Serif' \
  -V 'header-includes=\usepackage{float}\floatplacement{figure}{H}' \
  -V sansfont='PT Sans' -V monofont='Menlo' -V fontsize=11pt -o 'Отчёт.pdf'
