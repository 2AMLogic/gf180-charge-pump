file mkdir extfiles
drc off
crashbackups stop
locking disable
gds read $::env(PUMP_GDS)
load CHARGE_PUMP_HV
select top cell
flatten hvflat
load hvflat
select top cell
extract path extfiles
extract do unique
extract do resistance
extresist threshold 0
extresist mindelay 0
extresist minres 100
extract all
ext2spice lvs
ext2spice merge none
ext2spice hierarchy off
ext2spice cthresh 0.01
ext2spice extresist off
ext2spice -p extfiles -o device_cap.spice
ext2spice extresist on
ext2spice -p extfiles -o distributed.spice
quit -noprompt
