PROGRAM prog0
  VAR
    pompa AT %QX0.0 : BOOL;   (* coil 0 - pump actuator *)
    livello AT %QW0 : INT;    (* holding register 0 - tank level 0..1000 *)
  END_VAR
  IF pompa AND livello < 1000 THEN
    livello := livello + 1;   (* pump ON -> tank fills *)
  ELSIF NOT pompa AND livello > 0 THEN
    livello := livello - 1;   (* pump OFF -> tank drains *)
  END_IF;
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK task0(INTERVAL := T#100ms, PRIORITY := 0);
    PROGRAM instance0 WITH task0 : prog0;
  END_RESOURCE
END_CONFIGURATION
