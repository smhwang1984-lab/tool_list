# CATIA 없이 가짜 드로잉으로 입력 순서·행 추가·중지 조건을 검사한다.
# powershell -NoProfile -ExecutionPolicy Bypass -File catia_table\test_catia_table_fill.ps1
. "$PSScriptRoot\catia_table_fill.ps1"
$script:answers = @()
function Read-Host($Prompt) { $a, $script:answers = $script:answers; return [string]$a }
function New-List($Items) {
    $o = [pscustomobject]@{ Items = @($Items); Count = @($Items).Count }
    $o | Add-Member ScriptMethod Item { param($i) $this.Items[$i - 1] } -PassThru
}
function New-Table($Name, $R, $C) {
    $o = [pscustomobject]@{ Name = $Name; NumberOfRows = $R; NumberOfColumns = $C; Cells = @{}; Writes = 0; Locked = '' }
    $o | Add-Member ScriptMethod GetCellString { param($r, $c) [string]$this.Cells["$r,$c"] }
    $o | Add-Member ScriptMethod SetCellString { param($r, $c, $v)
        if ($r -lt 1 -or $r -gt $this.NumberOfRows -or $c -lt 1 -or $c -gt $this.NumberOfColumns) { throw 'range' }
        if ("$r,$c" -eq $this.Locked) { throw 'locked' }
        $this.Cells["$r,$c"] = $v; $this.Writes++ }
    return $o
}
function New-Doc($Tables, $Name = 'T.CATDrawing') {
    $view = [pscustomobject]@{ Name = 'Main'; Tables = (New-List $Tables) }
    $sheet = [pscustomobject]@{ Name = 'Sheet.1'; Views = (New-List $view) }
    [pscustomobject]@{ Name = $Name; FullName = "C:\$Name"; Sheets = [pscustomobject]@{ ActiveSheet = $sheet } }
}
function New-Catia($Docs) {
    $windows = @($Docs | ForEach-Object {
        [pscustomobject]@{ Parent = $_; Activated = 0 } | Add-Member ScriptMethod Activate { $this.Activated++ } -PassThru })
    [pscustomobject]@{ Windows = (New-List $windows); Documents = (New-List $Docs) }
}
$script:fail = 0
function Assert-That($Name, $Ok) { if ($Ok) { "ok   $Name" } else { "FAIL $Name"; $script:fail++ } }
function Get-Failure($Block) { try { & $Block | Out-Null; '' } catch { $_.Exception.Message } }

$r1 = "T01`tFACE MILL`tD50 F.MIL`t50`t15`t15`t4`t0.4`t90`t`t90`t115`tBT40-FMC22-90`t6000`t3840`tN1"
$r2 = "T08`tREAMER`tD10 RM`t10`t38`t40`t6`t`t`t2`t50`t140`tBT40-SK16-90`t800`t72`t"
$text = "$r1`n$r2"

$T0 = 'Tool_list_table'

$t = New-Table $T0 10 16; $t.Cells['3,3'] = 'OLD'; $t.Cells['10,1'] = 'T10'; $script:answers = @('Y')
$process = [pscustomobject]@{ Name = 'P.CATProcess'; FullName = 'C:\P.CATProcess' }
$catia = New-Catia @($process, (New-Doc $t))
Invoke-TableFill $catia $text
Assert-That 'T번호 = 행 위치' ($t.Cells['1,1'] -eq 'T01' -and $t.Cells['8,1'] -eq 'T08' -and $t.GetCellString(2, 1) -eq '')
Assert-That '없는 번호와 아래쪽 이전 값은 지움' ($t.Cells['3,3'] -ceq '' -and $t.Cells['10,1'] -ceq '')
Assert-That '글자 열만 앞에 한 칸' ($t.Cells['1,3'] -ceq ' D50 F.MIL' -and $t.Cells['1,4'] -ceq '50' -and $t.Cells['1,16'] -ceq ' N1')
Assert-That '빈 칸 자리 유지' ($t.Cells['8,10'] -eq '2' -and $t.GetCellString(8, 8) -eq '')
Assert-That '입력 후 드로잉 창으로 이동' ($catia.Windows.Item(2).Activated -eq 1 -and $catia.Windows.Item(1).Activated -eq 0)
$w = $t.Writes; $script:answers = @()
Invoke-TableFill (New-Catia (New-Doc $t)) $text
Assert-That '같은 내용이면 쓰지 않음' ($t.Writes -eq $w)

$t = New-Table $T0 5 16; $script:answers = @('Y')
Invoke-TableFill (New-Catia (New-Doc $t)) ("NO`tTYPE`tNAME`tD`tFL`tLCF`tF`tR`tSIG`tPL`tSO`tGL`t홀더`tSPINDL`tFEED`tREMARK`r`n$r1`r`n")
Assert-That '머리글 줄은 뺌' ($t.GetCellString(1, 1) -eq 'T01' -and $t.GetCellString(2, 1) -eq '')

$t = New-Table $T0 8 16; $t.Cells['1,1'] = 'OLD'; $script:answers = @('N')
Invoke-TableFill (New-Catia (New-Doc $t)) $text
Assert-That 'N이면 바꾸지 않음' ($t.Writes -eq 0 -and $t.Cells['1,1'] -eq 'OLD')

$t = New-Table $T0 7 16; $script:answers = @('Y')
$fail1 = Get-Failure { Invoke-TableFill (New-Catia (New-Doc $t)) $text }
Assert-That '행이 모자라면 쓰지 않고 중지' ($fail1 -like '*필요한 행 8행*' -and $t.Writes -eq 0)

$t = New-Table $T0 9 16; $t.Cells['1,1'] = '제목'; $script:answers = @('Y')
Invoke-TableFill (New-Catia (New-Doc $t)) $text 2
Assert-That 'StartRow 위쪽은 그대로' ($t.Cells['1,1'] -eq '제목' -and $t.Cells['2,1'] -eq 'T01' -and $t.Cells['9,1'] -eq 'T08')

$t = New-Table $T0 8 16; $t.Cells['1,16'] = ' N3, N4 황삭 후 확인'; $t.Cells['2,16'] = '예비'; $script:answers = @('Y')
Invoke-TableFill (New-Catia (New-Doc $t)) $text
Assert-That 'REMARK에 직접 적은 글 유지' ($t.Cells['1,16'] -ceq ' N1 황삭 후 확인' -and $t.Cells['2,16'] -ceq ' 예비')
$w = $t.Writes; $script:answers = @()
Invoke-TableFill (New-Catia (New-Doc $t)) ($text -replace 'N1\n', "N1 황삭 후 확인`n")
Assert-That '같은 글을 두 번 넣지 않음' ($t.Writes -eq $w)
foreach ($head in 'N1', 'N8(G41), N9', 'N2(G41/G42),N10', 'M300H1 N1, N2', 'M300·M200 N1', 'N1, M300H2≠H1:N2, N3 · M200:N4') {
    Assert-That "REMARK 앞부분: $head" ((Get-RemarkNote $head) -ceq '' -and (Get-RemarkNote "$head 메모") -ceq '메모')
}
Assert-That 'N번호가 아닌 글은 남김' ((Get-RemarkNote 'N1 M300 확인') -ceq 'M300 확인' -and (Get-RemarkNote 'NOTE') -ceq 'NOTE')

$t = New-Table $T0 3 16; $script:answers = @('Y')
$odd = @(($r1 -replace '^T01', 'T1' -replace 'BT40-FMC', 'T1 BT40-FMC'), ($r1 -replace 'D50', 'D63'), ($r1 -replace '^T01', '')) -join "`n"
$out = Invoke-TableFill (New-Catia (New-Doc $t)) $odd 6>&1 | Out-String
Assert-That '중복·번호 없는 공구는 빼고 알림' ($out -like '*중복으로 빠진 공구: T01 D63*' -and $out -like '*T번호가 없어 빠진 공구: D50*' -and $t.Cells['1,3'] -eq ' D50 F.MIL')
Assert-That 'T1 -> T01, 홀더 앞 T번호 제거' ($t.Cells['1,1'] -eq 'T01' -and $t.Cells['1,13'] -ceq ' BT40-FMC22-90')

$l1 = "T0101`tCNMG 120408`t0.8`t`t`tPCLNL`t`t외경`tL`t3`t`tG96S200`t0.2`tN1"
$t = New-Table $T0 4 14; $script:answers = @('Y')
Invoke-TableFill (New-Catia (New-Doc $t)) ("$l1`n$($l1 -replace 'T0101', 'T0111')`n" + ("`t" * 13) + "`n$($l1 -replace 'T0101', 'T0303')")
Assert-That '선반은 표 순서대로' ($t.Cells['1,1'] -eq 'T0101' -and $t.Cells['2,1'] -eq 'T0111' -and $t.GetCellString(3, 1) -eq '' -and $t.Cells['4,1'] -eq 'T0303' -and $t.Cells['1,6'] -ceq ' PCLNL')

$a = New-Table 'Table.1' 8 16; $b = New-Table 'tool_list_TABLE' 8 4; $script:answers = '1,3,99', '1,3,4,11', 'Y'
Invoke-TableFill (New-Catia (New-Doc @($a, $b))) $text
Assert-That '이름으로 찾고, 열이 모자라면 고르기' ($a.Writes -eq 0 -and $b.Cells['1,4'] -eq '90' -and $b.Cells['8,2'] -eq ' D10 RM')
$fail2 = Get-Failure { Invoke-TableFill (New-Catia (New-Doc $a)) $text }
Assert-That '이름이 다르면 중지하고 다른 테이블 이름을 알림' ($fail2 -like '*Main / Table.1*' -and $a.Writes -eq 0)

$a = New-Table $T0 8 16; $b = New-Table $T0 8 16; $script:answers = '2', 'Y'
$catia = New-Catia @((New-Doc $a 'A.CATDrawing'), (New-Doc $b 'B.CATDrawing'))
Invoke-TableFill $catia $text
Assert-That '여러 드로잉이면 번호로 고름' ($a.Writes -eq 0 -and $b.Writes -gt 0 -and $catia.Windows.Item(2).Activated -eq 1)

$t = New-Table $T0 8 16; $t.Locked = '1,2'; $script:answers = @('Y')
$fail3 = Get-Failure { Invoke-TableFill (New-Catia (New-Doc $t)) $text }
Assert-That '실패한 칸을 알리고 나머지는 입력' ($fail3 -like '*1행 2열*' -and $t.Cells['8,1'] -eq 'T08')

Assert-That '드로잉이 없으면 중지' ((Get-Failure { Invoke-TableFill (New-Catia $process) $text }) -like '*열려 있는 드로잉이 없습니다*')
Assert-That '클립보드가 툴리스트가 아니면 중지' ((Get-Failure { ConvertFrom-ToolText '안녕' }) -like '*툴리스트가 없습니다*')
"실패 $script:fail"
exit $script:fail
