# Sum Path에서 [표 복사]한 툴리스트를 열려 있는 CATIA V5 드로잉의 테이블에 순서대로 넣는다.
# 실행: catia_table_fill.bat (Windows PowerShell 5.1 필요 - pwsh 7에는 GetActiveObject가 없다)
# 드로잉을 저장하지 않는다. 확인(Y)을 받기 전에는 CATIA에서 읽기만 한다.
param([switch]$Pause)    # 앱 버튼으로 열면 결과를 읽을 수 있게 창을 잡아 둔다
$ErrorActionPreference = 'Stop'

function ConvertFrom-ToolText([string]$Text) {
    # 탭 = 칸, 줄바꿈 = 행. 빈 칸도 자리를 지켜야 하므로 탭은 지우지 않는다.
    $lines = @(($Text -replace "`r", '').TrimEnd("`n") -split "`n")
    $rows = New-Object System.Collections.ArrayList
    foreach ($line in $lines) { [void]$rows.Add([string[]]($line -split "`t")) }
    # CATIA 테이블에는 머리글이 없으므로 [머리글 포함]으로 복사했어도 첫 줄을 뺀다.
    if ($rows.Count -and ($rows[0][0].Trim() -in 'NO', 'TOOL NO')) { $rows.RemoveAt(0) }
    if (-not $rows.Count -or $rows[0].Count -lt 10) {
        throw "클립보드에 툴리스트가 없습니다. Sum Path에서 공구 리스트를 만든 뒤 다시 보내 주세요."
    }
    foreach ($row in $rows) {
        if ($row.Count -ne $rows[0].Count) { throw '복사한 표의 행마다 칸 수가 다릅니다. [표 복사]를 다시 해 주세요.' }
    }
    return , $rows
}

function Get-DrawingTables($Doc) {
    $found = New-Object System.Collections.ArrayList
    for ($s = 1; $s -le $Doc.Sheets.Count; $s++) {
        $sheet = $Doc.Sheets.Item($s)
        for ($v = 1; $v -le $sheet.Views.Count; $v++) {
            $view = $sheet.Views.Item($v)
            for ($t = 1; $t -le $view.Tables.Count; $t++) {
                $table = $view.Tables.Item($t)
                [void]$found.Add([pscustomobject]@{ Table = $table; Label = ('{0} / {1} / {2}' -f $sheet.Name, $view.Name, $table.Name) })
            }
        }
    }
    return , $found
}

function Read-Number([string]$Prompt, [int]$Default, [int]$Min, [int]$Max) {
    while ($true) {
        $answer = (Read-Host $Prompt).Trim()
        if ($answer -eq '' -and $Default -ge $Min) { return $Default }
        $n = 0
        if ([int]::TryParse($answer, [ref]$n) -and $n -ge $Min -and $n -le $Max) { return $n }
        Write-Host "  $Min ~ $Max 사이의 숫자를 넣어 주세요."
    }
}

function Select-TargetTable($Doc) {
    $selection = $Doc.Selection
    $picked = @()
    for ($i = 1; $i -le $selection.Count; $i++) {
        $item = $selection.Item($i)
        if ($item.Type -eq 'DrawingTable') { $picked += $item.Value }
    }
    if ($picked.Count -eq 1) {
        Write-Host ("테이블: {0} (CATIA에서 선택됨)" -f $picked[0].Name)
        return $picked[0]
    }
    $tables = Get-DrawingTables $Doc
    if (-not $tables.Count) { throw '이 드로잉에 CATIA 테이블이 없습니다. 삽입한 엑셀 시트는 테이블로 잡히지 않습니다.' }
    if ($tables.Count -eq 1) {
        Write-Host ("테이블: {0}" -f $tables[0].Label)
        return $tables[0].Table
    }
    Write-Host '테이블이 여러 개입니다.'
    for ($i = 0; $i -lt $tables.Count; $i++) {
        $t = $tables[$i].Table
        Write-Host ('  {0}. {1}  ({2}행 x {3}열)' -f ($i + 1), $tables[$i].Label, $t.NumberOfRows, $t.NumberOfColumns)
    }
    $n = Read-Number '넣을 테이블 번호' 0 1 $tables.Count
    return $tables[$n - 1].Table
}

function Select-ToolColumns($Rows, [int]$TableCols) {
    # 테이블 열이 모자라면 조용히 자르지 않고 어떤 열을 넣을지 묻는다. 결과는 0부터 센 열 번호.
    $count = $Rows[0].Count
    if ($count -le $TableCols) { return , [int[]](0..($count - 1)) }
    Write-Host ("툴리스트는 {0}열인데 테이블은 {1}열입니다. 넣을 열을 골라 주세요." -f $count, $TableCols)
    # 열 이름은 NC_Tool_List.py의 COLUMNS(밀링 16열) / LATHE_COLUMNS(선반 14열) 순서와 같다.
    $names = switch ($count) {
        16 { 'NO,TYPE,NAME,D,FL,LCF,F,R,SIG,PL,SO,GL,홀더,SPINDL,FEED,REMARK' -split ',' }
        14 { 'TOOL NO,INSERT,R,T,PITCH,홀더,SO,종류,방향,인선,D,SPINDL,FEED,REMARK' -split ',' }
        default { @('') * $count }
    }
    for ($c = 0; $c -lt $count; $c++) { Write-Host ('  {0,2}. {1}  {2}' -f ($c + 1), $names[$c], $Rows[0][$c]) }
    while ($true) {
        $parts = @((Read-Host "열 번호를 넣을 순서대로 (예: 1,2,3,11)") -split '[,\s]+' | Where-Object { $_ })
        $bad = @($parts | Where-Object { $_ -notmatch '^\d{1,2}$' -or [int]$_ -lt 1 -or [int]$_ -gt $count })
        if ($parts.Count -and -not $bad.Count -and $parts.Count -le $TableCols) {
            return , [int[]]($parts | ForEach-Object { [int]$_ - 1 })
        }
        Write-Host "  1 ~ $count 번호를 $TableCols 개까지 넣어 주세요."
    }
}

function Get-TableText($Table, [int]$RowCount) {
    $lines = @()
    for ($r = 1; $r -le $RowCount; $r++) {
        $cells = @(for ($c = 1; $c -le $Table.NumberOfColumns; $c++) { [string]$Table.GetCellString($r, $c) })
        $lines += ($cells -join "`t")
    }
    return , $lines
}

function Invoke-TableFill($Doc, [string]$Text) {
    $rows = ConvertFrom-ToolText $Text
    Write-Host ("드로잉: {0}" -f $Doc.Name)
    $table = Select-TargetTable $Doc
    $tableRows = [int]$table.NumberOfRows
    Write-Host ("크기: {0}행 x {1}열 / 툴리스트: {2}행 x {3}열" -f $tableRows, $table.NumberOfColumns, $rows.Count, $rows[0].Count)
    $cols = Select-ToolColumns $rows $table.NumberOfColumns
    $start = Read-Number '몇 행부터 넣을까요? (Enter = 1)' 1 1 ($tableRows + 1)
    $last = $start + $rows.Count - 1
    $addRows = [Math]::Max(0, $last - $tableRows)

    $before = Get-TableText $table $tableRows
    $changes = New-Object System.Collections.ArrayList
    $overwrites = 0
    for ($i = 0; $i -lt $rows.Count; $i++) {
        for ($k = 0; $k -lt $cols.Count; $k++) {
            $r = $start + $i
            $new = $rows[$i][$cols[$k]].Trim()
            $old = if ($r -le $tableRows) { ($before[$r - 1] -split "`t")[$k] } else { '' }
            if ($new -ceq $old) { continue }
            [void]$changes.Add([pscustomobject]@{ Row = $r; Col = $k + 1; Value = $new })
            if ($old.Trim()) {
                $overwrites++
                if ($overwrites -le 30) { Write-Host ("  {0}행 {1}열: '{2}' -> '{3}'" -f $r, ($k + 1), $old, $new) -ForegroundColor Yellow }
            }
        }
    }
    if ($overwrites -gt 30) { Write-Host ("  ... 외 {0}칸" -f ($overwrites - 30)) -ForegroundColor Yellow }

    Write-Host ''
    Write-Host ("{0} ~ {1}행에 넣습니다. 쓰는 칸 {2}개, 그중 기존 값이 바뀌는 칸 {3}개, 새로 추가하는 행 {4}개" -f $start, $last, $changes.Count, $overwrites, $addRows)
    $left = @(for ($r = $last + 1; $r -le $tableRows; $r++) { if ($before[$r - 1].Trim()) { $r } })
    if ($left.Count) { Write-Host ("주의: 아래쪽 {0}행에 이전 값이 남아 있습니다(지우지 않습니다)." -f ($left -join ', ')) -ForegroundColor Yellow }
    if (-not $changes.Count -and -not $addRows) { Write-Host '이미 같은 내용입니다.'; return }
    if ((Read-Host '입력할까요? (Y/N)').Trim() -notin 'Y', 'ㅛ') { Write-Host '취소했습니다. 드로잉은 바뀌지 않았습니다.'; return }

    if ($addRows) {
        for ($i = 0; $i -lt $addRows; $i++) { $table.AddRow(0) }    # 0 = 맨 끝
        # 행이 끝이 아닌 곳에 끼면 값이 엉뚱한 행에 들어간다. 넣기 전에 기존 내용이 제자리인지 본다.
        $after = Get-TableText $table $tableRows
        if ($table.NumberOfRows -ne $tableRows + $addRows -or ($after -join "`n") -cne ($before -join "`n")) {
            throw 'CATIA가 행을 맨 끝에 추가하지 않아 값을 넣지 않고 멈췄습니다. CATIA에서 Ctrl+Z로 되돌리고, 행을 직접 추가한 뒤 다시 실행해 주세요.'
        }
    }
    foreach ($c in $changes) { $table.SetCellString($c.Row, $c.Col, $c.Value) }

    $wrong = @($changes | Where-Object { [string]$table.GetCellString($_.Row, $_.Col) -cne $_.Value })
    if ($wrong.Count) {
        $where = ($wrong | Select-Object -First 10 | ForEach-Object { '{0}행 {1}열' -f $_.Row, $_.Col }) -join ', '
        throw ("{0}칸이 넣은 값과 다릅니다(병합된 칸인지 확인해 주세요): {1}" -f $wrong.Count, $where)
    }
    Write-Host ("완료: {0}칸을 넣고 다시 읽어 확인했습니다. 드로잉 저장은 CATIA에서 직접 해 주세요." -f $changes.Count) -ForegroundColor Green
}

function Get-CatiaDrawing {
    try { $catia = [Runtime.InteropServices.Marshal]::GetActiveObject('CATIA.Application') }
    catch { throw '실행 중인 CATIA를 찾지 못했습니다. CATIA가 켜져 있는지, 한쪽만 관리자 권한으로 실행하지 않았는지 확인해 주세요.' }
    try { $doc = $catia.ActiveDocument } catch { $doc = $null }
    if (-not $doc -or $doc.Name -notlike '*.CATDrawing') { throw 'CATIA에서 드로잉(CATDrawing) 창을 맨 앞에 놓고 다시 실행해 주세요.' }
    return $doc
}

if ($MyInvocation.InvocationName -ne '.') {
    $code = 0
    try { Invoke-TableFill (Get-CatiaDrawing) ([string](Get-Clipboard -Raw)) }
    catch { Write-Host ''; Write-Host ('[중지] ' + $_.Exception.Message) -ForegroundColor Red; $code = 1 }
    if ($Pause) { Write-Host ''; [void](Read-Host 'Enter를 누르면 창을 닫습니다') }
    exit $code
}
