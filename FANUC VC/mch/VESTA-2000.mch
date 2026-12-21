<?xml version="1.0"?>
<VcMachine Version="9.2" Unit="inch">
  <Information>
    <InfoUserName>T1</InfoUserName>
    <InfoDateTime>Wed Sep 16 19:55:16 2026</InfoDateTime>
    <InfoVericutVersion>9.2.2</InfoVericutVersion>
    <InfoBuildDate>January 26, 2022 </InfoBuildDate>
    <InfoLibraryDate>01/26/22</InfoLibraryDate>
  </Information>
  <PriorityType>positive_negative</PriorityType>
  <Table Name="Initial Machine Location">
    <Row Index="1" SubIndex="1" Auto="manual">
      <System>1</System>
      <Value>0</Value>
      <Value>0</Value>
      <Value>0</Value>
      <Value>0</Value>
      <Value>0</Value>
      <Value>0</Value>
      <Value>26.1</Value>
    </Row>
  </Table>
  <Table Name="Tool Change Retraction">
    <Row Index="1" SubIndex="1" Auto="manual">
      <System>1</System>
      <Value>0</Value>
      <Value>0</Value>
      <Value>1</Value>
    </Row>
  </Table>
  <Table Name="Tool Change Location">
    <Row Index="1" SubIndex="1" Auto="manual">
      <System>1</System>
      <Value>0</Value>
      <Value>0</Value>
      <Value>0</Value>
    </Row>
  </Table>
  <Collision>
    <Between Sub1="off" Sub2="off" Tol="0.0984251968504">
      <Component>X</Component>
      <Component>Spindle</Component>
    </Between>
  </Collision>
  <Component Name="Base"
   Subsystem="1"
   Type="base" Visible="machine" Enabled="on" Draw="shaded" XRGB="0x004B4B4B">
    <Attach></Attach>
    <Position X="0" Y="16.7322834646" Z="0"/>
    <Rotation I="0" J="0" K="0"/>
    <Appearance Name="Steel" Ambient="0.3" Diffuse="0.8" Reflect="0.2" Specular="0.5" Shininess="64" Translucency="1" XRGB="0x004B4B4B"/>
    <Block Length="29" Width="40" Height="7" Visible="on" Enabled="on" XRGB="0x00969696">
      <Appearance Name="Steel" Ambient="0.3" Diffuse="0.8" Reflect="0.2" Specular="0.5" Shininess="64" Translucency="1" XRGB="0x00969696"/>
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="1" Z="0"/>
        <MatrixZAxis X="0" Y="0" Z="1"/>
        <MatrixOrigin X="-14.5" Y="-16.7322834646" Z="-13.5"/>
      </ModelMatrix>
    </Block>
  </Component>
  <Component Name="Y"
   Subsystem="1"
   Type="linear" Visible="machine" Enabled="on" Draw="shaded" XRGB="0x004B697D">
    <Attach>Base</Attach>
    <Position X="0" Y="-16.4606181102" Z="0"/>
    <Rotation I="0" J="0" K="0"/>
    <Appearance Name="Steel" Ambient="0.3" Diffuse="0.8" Reflect="0.2" Specular="0.5" Shininess="64" Translucency="1" XRGB="0x004B697D"/>
    <Link Axis="Y" PartSide="auto" Register="Y"
     RapidRate="200" Accel="20" Decel="20" MaxLinearVelocity="393.700787402" MaxCornerVelocity="25">
      <AxisPriority PriorityGroup="0" PriorityPos="2" InterpolatedPos="off" PriorityNeg="1" InterpolatedNeg="off"/>
      <TlRecord TlGroup="0" TlComp="Y" TlMin="-16.7322834646" TlMax="16.7322834646" TlMinWarn="0" TlMaxWarn="0" TlCompCond="" TlMinCond="0" TlMaxCond="0" TlIgnore="off"/>
    </Link>
    <Block Length="1" Width="17" Height="6" Visible="on" Enabled="on" XRGB="0x80000000">
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="1" Z="0"/>
        <MatrixZAxis X="0" Y="0" Z="1"/>
        <MatrixOrigin X="-16" Y="-8.5" Z="-12"/>
      </ModelMatrix>
    </Block>
    <Block Length="1" Width="17" Height="6" Visible="on" Enabled="on" XRGB="0x80000000">
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="1" Z="0"/>
        <MatrixZAxis X="0" Y="0" Z="1"/>
        <MatrixOrigin X="15" Y="-8.5" Z="-12"/>
      </ModelMatrix>
    </Block>
    <SWEEP Unit="inch" Visible="on" Enabled="on" XRGB="0x80000000">
      <File>C:\Program Files\CGTech\VERICUT 9.2.2\library\basic_3axes_vmill_xsupport.swp</File>
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="6.12323399574e-17" Z="1"/>
        <MatrixZAxis X="0" Y="-1" Z="6.12323399574e-17"/>
        <MatrixOrigin X="16" Y="8.5" Z="-6"/>
      </ModelMatrix>
    </SWEEP>
    <SWEEP Unit="inch" Visible="on" Enabled="on" XRGB="0x80000000">
      <File>C:\Program Files\CGTech\VERICUT 9.2.2\library\basic_3axes_vmill_xsupport.swp</File>
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="6.12323399574e-17" Z="1"/>
        <MatrixZAxis X="0" Y="-1" Z="6.12323399574e-17"/>
        <MatrixOrigin X="16" Y="-7.5" Z="-6"/>
      </ModelMatrix>
    </SWEEP>
    <SWEEP Unit="inch" Visible="on" Enabled="on" XRGB="0x80000000">
      <File>C:\Program Files\CGTech\VERICUT 9.2.2\library\basic_3axes_vmill_xsupport.swp</File>
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="-1" Y="1.22464679915e-16" Z="0"/>
        <MatrixYAxis X="-7.49879891331e-33" Y="-6.12323399574e-17" Z="1"/>
        <MatrixZAxis X="1.22464679915e-16" Y="1" Z="6.12323399574e-17"/>
        <MatrixOrigin X="-16" Y="-8.5" Z="-6"/>
      </ModelMatrix>
    </SWEEP>
    <SWEEP Unit="inch" Visible="on" Enabled="on" XRGB="0x80000000">
      <File>C:\Program Files\CGTech\VERICUT 9.2.2\library\basic_3axes_vmill_xsupport.swp</File>
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="-1" Y="1.22464679915e-16" Z="0"/>
        <MatrixYAxis X="-7.49879891331e-33" Y="-6.12323399574e-17" Z="1"/>
        <MatrixZAxis X="1.22464679915e-16" Y="1" Z="6.12323399574e-17"/>
        <MatrixOrigin X="-16" Y="7.5" Z="-6"/>
      </ModelMatrix>
    </SWEEP>
    <Block Length="72" Width="19" Height="1" Visible="on" Enabled="on" XRGB="0x80000000">
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="1" Z="0"/>
        <MatrixZAxis X="0" Y="0" Z="1"/>
        <MatrixOrigin X="-36" Y="-9.5" Z="-6"/>
      </ModelMatrix>
    </Block>
  </Component>
  <Component Name="X"
   Subsystem="1"
   Type="linear" Visible="machine" Enabled="on" Draw="shaded" XRGB="0x004B4B4B">
    <Attach>Y</Attach>
    <Position X="0" Y="-0.271665354331" Z="0"/>
    <Rotation I="0" J="0" K="0"/>
    <Appearance Name="Steel" Ambient="0.3" Diffuse="0.8" Reflect="0.2" Specular="0.5" Shininess="64" Translucency="1" XRGB="0x004B4B4B"/>
    <Link Axis="X" PartSide="auto" Register="X"
     RapidRate="200" Accel="20" Decel="20" MaxLinearVelocity="393.700787402" MaxCornerVelocity="25">
      <AxisPriority PriorityGroup="0" PriorityPos="2" InterpolatedPos="off" PriorityNeg="1" InterpolatedNeg="off"/>
      <TlRecord TlGroup="0" TlComp="X" TlMin="-39.4094488189" TlMax="39.4881889764" TlMinWarn="0" TlMaxWarn="0" TlCompCond="" TlMinCond="0" TlMaxCond="0" TlIgnore="off"/>
    </Link>
    <STL Unit="millimeter" Normal="outward" Visible="on" Enabled="on" HasOpenSurface="off" XRGB="0x80000000">
      <File>C:\Users\T1\Documents\Vericut_Machine\04. 302_VESTA2000\VESTA_TABLE.stl</File>
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="1" Z="0"/>
        <MatrixZAxis X="0" Y="0" Z="1"/>
        <MatrixOrigin X="0" Y="-2.65471259843" Z="36.0748031496"/>
      </ModelMatrix>
    </STL>
  </Component>
  <Component Name="Attach"
   Subsystem="1"
   Type="attach" Visible="machine" Enabled="on" Draw="shaded" XRGB="0x00FF0000">
    <Attach>X</Attach>
    <Position X="0" Y="0" Z="0"/>
    <Rotation I="0" J="0" K="0"/>
    <Appearance Name="Steel" Ambient="0.3" Diffuse="0.8" Reflect="0.2" Specular="0.5" Shininess="64" Translucency="1" XRGB="0x00FF0000"/>
  </Component>
  <Component Name="Z"
   Subsystem="1"
   Type="linear" Visible="machine" Enabled="on" Draw="shaded" XRGB="0x00000096">
    <Attach>Base</Attach>
    <Position X="0" Y="-16.5354330709" Z="37.4015748031"/>
    <Rotation I="0" J="0" K="0"/>
    <Appearance Name="Steel" Ambient="0.3" Diffuse="0.8" Reflect="0.2" Specular="0.5" Shininess="64" Translucency="1" XRGB="0x00000096"/>
    <Link Axis="Z" PartSide="auto" Register="Z"
     RapidRate="200" Accel="20" Decel="20" MaxLinearVelocity="393.700787402" MaxCornerVelocity="25">
      <AxisPriority PriorityGroup="0" PriorityPos="1" InterpolatedPos="off" PriorityNeg="2" InterpolatedNeg="off"/>
      <TlRecord TlGroup="0" TlComp="Z" TlMin="-31.5354330709" TlMax="0" TlMinWarn="0" TlMaxWarn="0" TlCompCond="" TlMinCond="0" TlMaxCond="0" TlIgnore="off"/>
    </Link>
    <STL Unit="millimeter" Normal="outward" Visible="on" Enabled="on" HasOpenSurface="off" XRGB="0x80000000">
      <File>C:\Users\T1\Documents\Vericut_Machine\04. 302_VESTA2000\VESTA_Z-AXIS.stl</File>
      <EdgeAngle>30</EdgeAngle>
      <ModelMatrix>
        <MatrixXAxis X="1" Y="0" Z="0"/>
        <MatrixYAxis X="0" Y="1" Z="0"/>
        <MatrixZAxis X="0" Y="0" Z="1"/>
        <MatrixOrigin X="3.08456692913" Y="-2.92834645669" Z="-1.32677165354"/>
      </ModelMatrix>
    </STL>
  </Component>
  <Component Name="Spindle"
   Subsystem="1"
   Type="spindle" Visible="machine" Enabled="on" Draw="shaded" XRGB="0x006495ED">
    <Attach>Z</Attach>
    <Position X="0" Y="0" Z="0"/>
    <Rotation I="0" J="0" K="0"/>
    <Appearance Name="Default" Ambient="0.2" Diffuse="0.7" Reflect="0.2" Specular="1" Shininess="6" Translucency="1" XRGB="0x006495ED"/>
    <Link Axis="Z" PartSide="auto" Register="Spindle">
    </Link>
  </Component>
  <Component Name="Tool"
   Subsystem="1"
   Type="tool" Visible="all" Enabled="on" Draw="shaded" XRGB="0x009370DB">
    <Attach>Spindle</Attach>
    <Position X="0" Y="0" Z="0"/>
    <Rotation I="0" J="0" K="0"/>
    <Appearance Name="Steel" Ambient="0.3" Diffuse="0.8" Reflect="0.2" Specular="0.5" Shininess="64" Translucency="1" XRGB="0x009370DB"/>
    <Tool TurretIndex="1"/>
    <Link Axis="Z" PartSide="auto" Register="Tool">
    </Link>
  </Component>
  <Preview Image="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"/>
</VcMachine>
