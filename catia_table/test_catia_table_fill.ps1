# CATIA 없이 가짜 드로잉으로 입력 순서·행 추가·중지 조건을 검사한다.
# powershell -NoProfile -ExecutionPolicy Bypass -File catia_table\test_catia_table_fill.ps1
. "$PSScriptRoot\catia_table_fill.ps1"
$script:answers = @()
function Read-Host($Prompt) { $a, $script:answers = $script:answers; return [string]$a }
function New-List($Items) {
    $o = [pscustomobject]@{ Items = @($Items); Count = @($Items).Count }
    $o | Add-Member ScriptMethod Item { param($i) $this.Items[$i - 1] } -PassThru
}
function New-Table($Name, $R, $C, $AddAt = 'end') {
    $o = [pscustomobject]@{ Name = $Name; NumberOfRows = $R; NumberOfColumns = $C; Cells = @{}; AddAt = $AddAt; Writes = 0 }
    $o | Add-Member ScriptMethod GetCellString { param($r, $c) [string]$this.Cells["$r,$c"] }
    $o | Add-Member ScriptMethod SetCellString { param($r, $c, $v)
        if ($r -lt 1 -or $r -gt $this.NumberOfRows -or $c -lt 1 -or $c -gt $this.NumberOfColumns) { throw 'range' }
        $this.Cells["$r,$c"] = $v; $this.Writes++ }
    $o | Add-Member ScriptMethod AddRow { param($r)
        if ($this.AddAt -eq 'top') {
            $n = @{}; foreach ($k in $this.Cells.Keys) { $p = $k -split ','; $n["$([int]$p[0] + 1),$($p[1])"] = $this.Cells[$k] }; $this.Cells = $n }
        $this.NumberOfRows++ }
    return $o
}
function New-Doc($Tables, $Selected) {
    $view = [pscustomobject]@{ Name = 'Main'; Tables = (New-List $Tables) }
    $sheet = [pscustomobject]@{ Name = 'Sheet.1'; Views = (New-List $view) }
    $sel = if ($Selected) { New-List ([pscustomobject]@{ Type = 'DrawingTable'; Value = $Selected }) } else { [pscustomobject]@{ Count = 0 } }
    [pscustomobject]@{ Name = 'T.CATDrawing'; Sheets = (New-List $sheet); Selection = $sel }
}
$script:fail = 0
function Assert-That($Name, $Ok) { if ($Ok) { "ok   $Name" } else { "FAIL $Name"; $script:fail++ } }
function Get-Failure($Block) { try { & $Block | Out-Null; '' } catch { $_.Exception.Message } }

$r1 = "T01`tFACE MILL`tD50 F.MIL`t50`t15`t15`t4`t0.4`t90`t`t90`t115`tBT40-FMC22-90`t6000`t3840`tN1"
$r2 = "T08`tREAMER`tD10 RM`t10`t38`t40`t6`t`t`t2`t50`t140`tBT40-SK16-90`t800`t72`t"
$text = "$r1`n$r2"

$t = New-Table 'A' 5 16; $script:answers = '', 'Y'
Invoke-TableFill (New-Doc $t) $text
Assert-That '1행부터 순서대로, 빈 칸 자리 유지' ($t.GetCellString(1, 11) -eq '90' -and $t.GetCellString(2, 10) -eq '2' -and $t.GetCellString(2, 8) -eq '' -and $t.GetCellString(1, 16) -eq 'N1')
$w = $t.Writes; $script:answers = @('')
Invoke-TableFill (New-Doc $t) $text
Assert-That '같은 내용이면 쓰지 않음' ($t.Writes -eq $w)

$t = New-Table 'A' 5 16; $script:answers = '', 'Y'
Invoke-TableFill (New-Doc $t) ("NO`tTYPE`tNAME`tD`tFL`tLCF`tF`tR`tSIG`tPL`tSO`tGL`t홀더`tSPINDL`tFEED`tREMARK`r`n$r1`r`n")
Assert-That '머리글 줄은 뺌' ($t.GetCellString(1, 1) -eq 'T01' -and $t.GetCellString(2, 1) -eq '')

$t = New-Table 'A' 5 16; $t.Cells['1,1'] = 'OLD'; $script:answers = '', 'N'
Invoke-TableFill (New-Doc $t) $text
Assert-That 'N이면 바꾸지 않음' ($t.Writes -eq 0 -and $t.Cells['1,1'] -eq 'OLD')

$t = New-Table 'A' 2 16; $t.Cells['1,1'] = '제목'; $script:answers = '2', 'Y'
Invoke-TableFill (New-Doc $t) $text
Assert-That '모자란 행을 끝에 추가' ($t.NumberOfRows -eq 3 -and $t.Cells['1,1'] -eq '제목' -and $t.Cells['3,1'] -eq 'T08')

$t = New-Table 'A' 2 16 'top'; $t.Cells['1,1'] = '제목'; $script:answers = '2', 'Y'
$m = Get-Failure { Invoke-TableFill (New-Doc $t) $text }
Assert-That '행이 끝에 안 붙으면 쓰지 않고 중지' ($m -like '*멈췄습니다*' -and $t.Writes -eq 0)

$a = New-Table 'A' 5 16; $b = New-Table 'B' 5 4; $script:answers = '2', '1,3,99', '1,3,4,11', '', 'Y'
Invoke-TableFill (New-Doc @($a, $b)) $text
Assert-That '테이블·열 고르기' ($a.Writes -eq 0 -and $b.GetCellString(1, 4) -eq '90' -and $b.GetCellString(2, 2) -eq 'D10 RM')

$a = New-Table 'A' 5 16; $b = New-Table 'B' 5 16; $script:answers = '', 'Y'
Invoke-TableFill (New-Doc @($a, $b) $b) $text
Assert-That 'CATIA에서 선택한 테이블 우선' ($a.Writes -eq 0 -and $b.Writes -gt 0)

Assert-That '클립보드가 툴리스트가 아니면 중지' ((Get-Failure { ConvertFrom-ToolText '안녕' }) -like '*툴리스트가 없습니다*')
"실패 $script:fail"
exit $script:fail
