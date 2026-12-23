# Sum Path에서 [표 복사]한 툴리스트를 열려 있는 CATIA V5 드로잉의 테이블에 넣는다.
# 입력 규칙은 CATIA 매크로 02_ToolList_ToTable.CATScript와 같다(README.md 참고).
# 실행: catia_table_fill.bat (Windows PowerShell 5.1 필요 - pwsh 7에는 GetActiveObject가 없다)
# 드로잉을 저장하지 않는다. 확인(Y)을 받기 전에는 CATIA에서 읽기만 한다.
param(
    [switch]$Pause,        # 앱 버튼으로 열면 결과를 읽을 수 있게 창을 잡아 둔다
    [int]$StartRow = 1     # T01이 들어갈 행(제목 줄이 1줄 있으면 2)
)
$ErrorActionPreference = 'Stop'
$TableName = 'Tool_list_table'
# 열 이름은 NC_Tool_List.py의 COLUMNS(밀링 16열) / LATHE_COLUMNS(선반 14열) 순서와 같다.
$MillColumns = 'NO,TYPE,NAME,D,FL,LCF,F,R,SIG,PL,SO,GL,홀더,SPINDL,FEED,REMARK' -split ','
$LatheColumns = 'TOOL NO,INSERT,R,T,PITCH,홀더,SO,종류,방향,인선,D,SPINDL,FEED,REMARK' -split ','
$PadColumns = 'TYPE', 'NAME', 'INSERT', '홀더', 'SPINDL', 'FEED', 'REMARK'    # 값 앞에 한 칸 띄울 열

# 앱이 만드는 REMARK(_format_remark)의 N번호 부분: "N8(G41), N9" / "M300H1 N1, N2" / "N1, M300H1:N2 · M200:N3"
$n = 'N\d+(?:\([^)]*\))*'
$ns = "$n(?:\s*,\s*$n)*"
$m = 'M[23]00(?:H\d+(?:≠H\d+)?)?'
$group = "$m(?:·$m)*:$ns"
$groups = "$group(?:\s*·\s*$group)*"
$RemarkHead = "^\s*(?:$ns\s*,\s*$groups|$groups|$m(?:·$m)*\s+$ns|$ns)(?=[\s,]|$)[\s,]*"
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

function Get-RemarkNote([string]$Text) {
    # REMARK에서 앞쪽 N번호 목록을 뺀 나머지(드로잉에 직접 적은 글)
    return ($Text -replace $RemarkHead, '').Trim()
}

function Get-ToolSlots($Rows) {
    # 행 자리(1부터) -> 값. 밀링은 T번호 = 행 위치. 선반은 T0101/T0111처럼 옵셋마다 행이 따로라
    # 번호로 자리를 정할 수 없어 앱의 표 순서를 그대로 쓴다.
    $slots = @{}; $dup = @(); $noNumber = @()
    $lathe = $Rows[0].Count -eq $LatheColumns.Count
    for ($i = 0; $i -lt $Rows.Count; $i++) {
        $row = [string[]]@($Rows[$i] | ForEach-Object { $_.Trim() })
        if (-not ($row -join '')) { continue }
        $holder = if ($lathe) { 5 } else { 12 }
        if ($holder -lt $row.Count) { $row[$holder] = $row[$holder] -replace '^T\d+\s+', '' }
        if ($lathe) { $slots[$i + 1] = $row; continue }
        if ($row[0] -notmatch '^T?0*([1-9]\d{0,5})$') { $noNumber += (($row[0], $row[2]) -join ' ').Trim(); continue }
        $number = [int]$Matches[1]
        $row[0] = 'T{0:00}' -f $number
        if (-not $slots.ContainsKey($number)) { $slots[$number] = $row }
        elseif (($slots[$number] -join "`t") -cne ($row -join "`t")) { $dup += ($row[0], $row[2]) -join ' ' }
    }
    if (-not $slots.Count) { throw 'T번호가 있는 공구가 없습니다.' }
    return [pscustomobject]@{ Slots = $slots; Max = [int]($slots.Keys | Measure-Object -Maximum).Maximum; Dup = $dup; NoNumber = $noNumber; Lathe = $lathe }
}

function Get-OpenDrawings($Catia) {
    # 창이 있는 드로잉(뒤에 가려져 있어도 됨). 창에서 못 얻으면 열린 문서 전체에서 찾는다.
    $found = New-Object System.Collections.ArrayList
    $names = @()
    for ($i = 1; $i -le $Catia.Windows.Count; $i++) {
        try { $window = $Catia.Windows.Item($i); $doc = $window.Parent; $name = [string]$doc.Name; $full = [string]$doc.FullName } catch { continue }
        if ($name -notlike '*.CATDrawing' -or $names -contains $full) { continue }
        $names += $full
        [void]$found.Add([pscustomobject]@{ Doc = $doc; Window = $window })
    }
    if (-not $found.Count) {
        for ($i = 1; $i -le $Catia.Documents.Count; $i++) {
            try { $doc = $Catia.Documents.Item($i); $name = [string]$doc.Name } catch { continue }
            if ($name -like '*.CATDrawing') { [void]$found.Add([pscustomobject]@{ Doc = $doc; Window = $null }) }
        }
    }
    return , $found
}

function Show-Drawing($Target) {
    try { if ($Target.Window) { $Target.Window.Activate() } else { $Target.Doc.Activate() } }
    catch { Write-Host ('드로잉 창으로 이동하지 못했습니다. CATIA의 창 메뉴에서 여세요: {0}' -f $Target.Doc.Name) -ForegroundColor Yellow }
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

function Select-TargetTable($Catia) {
    # 드로잉마다 지금 펼쳐진 시트에서 이름이 $TableName인 테이블만 대상으로 한다.
    $drawings = Get-OpenDrawings $Catia
    if (-not $drawings.Count) { throw '열려 있는 드로잉이 없습니다. 테이블이 있는 CATDrawing을 CATIA에 열어 두세요.' }
    $tables = New-Object System.Collections.ArrayList
    $sheets = @(); $others = @()
    foreach ($drawing in $drawings) {
        $sheet = $drawing.Doc.Sheets.ActiveSheet
        $sheets += '{0} / {1}' -f $drawing.Doc.Name, $sheet.Name
        for ($v = 1; $v -le $sheet.Views.Count; $v++) {
            $view = $sheet.Views.Item($v)
            for ($t = 1; $t -le $view.Tables.Count; $t++) {
                $table = $view.Tables.Item($t)
                if (([string]$table.Name).Trim() -ne $TableName) { $others += '{0} / {1}' -f $view.Name, $table.Name; continue }
                [void]$tables.Add([pscustomobject]@{
                    Table = $table; Doc = $drawing.Doc; Window = $drawing.Window
                    Label = ('{0} / {1} / {2} / {3}' -f $drawing.Doc.Name, $sheet.Name, $view.Name, $table.Name) })
            }
        }
    }
    if (-not $tables.Count) {
        if (-not $others.Count) { $others = @('없음') }
        throw ("현재 펼쳐진 시트에 이름이 {0}인 테이블이 없어 입력하지 않았습니다.`n  확인한 시트: {1}`n  그 시트의 다른 테이블: {2}" -f $TableName, ($sheets -join ', '), ($others -join ', '))
    }
    if ($tables.Count -eq 1) { return $tables[0] }
    Write-Host ('이름이 {0}인 테이블이 {1}개입니다.' -f $TableName, $tables.Count)
    for ($i = 0; $i -lt $tables.Count; $i++) {
        $t = $tables[$i].Table
        Write-Host ('  {0}. {1}  ({2}행 x {3}열)' -f ($i + 1), $tables[$i].Label, $t.NumberOfRows, $t.NumberOfColumns)
    }
    return $tables[(Read-Number '넣을 테이블 번호' 0 1 $tables.Count) - 1]
}
function Get-ColumnNames([int]$Count) {
    if ($Count -eq $MillColumns.Count) { return $MillColumns }
    if ($Count -eq $LatheColumns.Count) { return $LatheColumns }
    return @('') * $Count
}

function Select-ToolColumns($Rows, [int]$TableCols) {
    # 테이블 열이 모자라면 조용히 자르지 않고 어떤 열을 넣을지 묻는다. 결과는 0부터 센 열 번호.
    $count = $Rows[0].Count
    if ($count -le $TableCols) { return , [int[]](0..($count - 1)) }
    Write-Host ("툴리스트는 {0}열인데 테이블은 {1}열입니다. 넣을 열을 골라 주세요." -f $count, $TableCols)
    $names = Get-ColumnNames $count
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

function Invoke-TableFill($Catia, [string]$Text, [int]$StartRow = 1) {
    $rows = ConvertFrom-ToolText $Text
    $tools = Get-ToolSlots $rows
    $target = Select-TargetTable $Catia
    $table = $target.Table
    $tableRows = [int]$table.NumberOfRows
    Write-Host ("테이블: {0} ({1}행 x {2}열)" -f $target.Label, $tableRows, $table.NumberOfColumns)
    $needed = $StartRow + $tools.Max - 1
    if ($needed -gt $tableRows) {
        throw ("테이블 행이 모자라 입력하지 않았습니다. 테이블 {0}행, 필요한 행 {1}행" -f $tableRows, $needed)
    }
    $names = Get-ColumnNames $rows[0].Count
    $cols = Select-ToolColumns $rows $table.NumberOfColumns

    # 바뀔 칸 계산(여기까지 읽기만 함). 공구가 없는 행은 이전 값을 지운다.
    $changes = New-Object System.Collections.ArrayList
    $overwrites = 0
    for ($r = $StartRow; $r -le $tableRows; $r++) {
        $row = $tools.Slots[$r - $StartRow + 1]
        for ($k = 0; $k -lt $cols.Count; $k++) {
            $name = $names[$cols[$k]]
            $old = [string]$table.GetCellString($r, $k + 1)
            $new = if ($row) { $row[$cols[$k]] } else { '' }
            if ($name -eq 'REMARK') {
                # 드로잉에 직접 적은 글은 남긴다. 앱 REMARK에 이미 있는 글이면 두 번 넣지 않는다.
                $note = Get-RemarkNote $old
                if ($note -and (Get-RemarkNote $new) -cne $note) { $new = "$new $note".Trim() }
            }
            if ($new -and $name -in $PadColumns) { $new = " $new" }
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
    if ($tools.Lathe) { Write-Host ("공구 {0}개 (선반: 표 순서대로)" -f $tools.Slots.Count) }
    else {
        Write-Host ("공구 {0}개, 마지막 번호 T{1:00} (T번호 = 행 위치)" -f $tools.Slots.Count, $tools.Max)
        $gaps = @(for ($i = 1; $i -le $tools.Max; $i++) { if (-not $tools.Slots.ContainsKey($i)) { 'T{0:00}' -f $i } })
        if ($gaps.Count) { Write-Host ('빈 번호: ' + ($gaps -join ' ')) }
    }
    if ($tools.Dup.Count) { Write-Host ('번호 중복으로 빠진 공구: ' + ($tools.Dup -join ', ')) -ForegroundColor Yellow }
    if ($tools.NoNumber.Count) { Write-Host ('T번호가 없어 빠진 공구: ' + ($tools.NoNumber -join ', ')) -ForegroundColor Yellow }
    if (-not $changes.Count) { Write-Host '이미 같은 내용입니다.'; Show-Drawing $target; return }
    Write-Host ("쓰는 칸 {0}개, 그중 기존 값이 바뀌거나 지워지는 칸 {1}개. REMARK에 직접 적은 글은 유지합니다." -f $changes.Count, $overwrites)
    if ((Read-Host '입력할까요? (Y/N)').Trim() -notin 'Y', 'ㅛ') { Write-Host '취소했습니다. 드로잉은 바뀌지 않았습니다.'; return }

    # 한 칸이 실패해도 나머지를 넣고, 다시 읽어 다른 칸을 모두 알린다.
    $wrong = @()
    foreach ($c in $changes) {
        try { $table.SetCellString($c.Row, $c.Col, $c.Value); $ok = [string]$table.GetCellString($c.Row, $c.Col) -ceq $c.Value }
        catch { $ok = $false }
        if (-not $ok) { $wrong += '{0}행 {1}열' -f $c.Row, $c.Col }
    }
    Show-Drawing $target
    if ($wrong.Count) {
        throw ("{0}칸이 넣은 값과 다릅니다. 병합된 칸이나 잠긴 뷰인지 확인해 주세요: {1}" -f $wrong.Count, (($wrong | Select-Object -First 10) -join ', '))
    }
    Write-Host ("완료: {0}칸을 넣고 다시 읽어 확인했습니다. 드로잉 저장은 CATIA에서 직접 해 주세요." -f $changes.Count) -ForegroundColor Green
}

function Get-Catia {
    try { return [Runtime.InteropServices.Marshal]::GetActiveObject('CATIA.Application') }
    catch { throw '실행 중인 CATIA를 찾지 못했습니다. CATIA가 켜져 있는지, 한쪽만 관리자 권한으로 실행하지 않았는지 확인해 주세요.' }
}

if ($MyInvocation.InvocationName -ne '.') {
    $code = 0
    try { Invoke-TableFill (Get-Catia) ([string](Get-Clipboard -Raw)) $StartRow }
    catch { Write-Host ''; Write-Host ('[중지] ' + $_.Exception.Message) -ForegroundColor Red; $code = 1 }
    if ($Pause) { Write-Host ''; [void](Read-Host 'Enter를 누르면 창을 닫습니다') }
    exit $code
}
