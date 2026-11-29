-- Allow long inline paths and identifiers to wrap in narrow PDF columns.
function Code(code)
  if FORMAT ~= "latex" then
    return nil
  end
  local latex = pandoc.write(pandoc.Pandoc({pandoc.Plain({code})}), "latex")
  latex = latex:gsub("[/_%-]", "%0\\allowbreak{}"):gsub("%s+$", "")
  return pandoc.RawInline("latex", latex)
end

-- Preserve Pandoc's longtable layout and repeat its header on page breaks.
function Table(table)
  if FORMAT ~= "latex" then
    return nil
  end

  local latex = pandoc.write(pandoc.Pandoc({table}), "latex")
  local columns = #table.colspecs
  local cell_width = ([[\linewidth - %d\tabcolsep - %d\arrayrulewidth]]):format(
    2 * columns, columns + 1
  )

  -- Pandoc omits outer padding. Reserve room for padding and every vertical rule.
  local bordered, count = latex:gsub(
    [[(\begin{longtable}%[%]{)@{}(.-)@{}}]],
    function(start, spec)
      spec = spec:gsub([[(\linewidth %- %d+\tabcolsep)]], cell_width)
      spec = spec:gsub([[(}%s*)([>lcr])]], "%1|%2")
      return start .. "|" .. spec .. "|}"
    end,
    1
  )
  if count == 0 then
    return nil
  end

  bordered = bordered:gsub([[(\\)]] .. "\n", [[%1 \hline]] .. "\n")
  bordered = bordered:gsub([[\toprule\noalign{}]], [[\hline \rowcolor{ReportTableHeader}]])
  bordered = bordered:gsub([[\midrule\noalign{}]] .. "\n", "")
  bordered = bordered:gsub([[\bottomrule\noalign{}]] .. "\n", "")
  bordered = bordered:gsub([[(\begin{minipage}%[b%]{\linewidth}\ragged%a+)]], [[%1\bfseries]])

  return pandoc.RawBlock("latex", [[
\begingroup
\setlength{\tabcolsep}{5pt}
\setlength{\arrayrulewidth}{0.45pt}
\setlength{\extrarowheight}{1pt}
\renewcommand{\arraystretch}{1.16}
\arrayrulecolor{ReportTableGrid}
]] .. bordered .. "\n" .. [[\endgroup]])
end
