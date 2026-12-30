#!/bin/sh
B=/bin/busybox
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
export LC_ALL=C XDG_RUNTIME_DIR=/run/wayland
unset IDEMU_REQUIRE_SHM
export LD_LIBRARY_PATH=/usr/lib/hmi8:/usr/lib/hmi8/applet:/usr/lib:/lib:/usr/local/lib:/usr/lib64:/lib64
$B mkdir -p /run/wayland /run/hmi /run/dlt-files/dltpipes /run/dbus /mnt/share/hmi /mnt/iba/ibaroot /var/opt/public/sps/sps_rsu/releasenotes /var/opt/public/hmi /var/data
$B chmod 1777 /tmp
$B chmod 0777 /run/wayland
$B ifconfig lo 127.0.0.1 up 2>&1 || true
ulimit -c 0
$B echo '=== V10 ORIGINAL SERVICE UNITS ==='
for name in hmi8 hmi codingshm vsomeipd winston dlt; do
 for f in /lib/systemd/system/$name.service /etc/systemd/system/$name.service; do
  if [ -f "$f" ]; then $B echo "--- $f"; $B cat "$f"; fi
 done
done
$B echo '=== V10 RESOURCES AND CONFIG ==='
for f in /usr/bin/Hmi8 /usr/lib/hmi8 /usr/lib/hmi8/applet /mnt/dataro/data/hmi8 /mnt/iba/ibaroot /etc/vsomeip /dev/dri /run/wayland /usr/bin/winston /usr/bin/CodingShmApp; do $B ls -ld "$f" 2>&1; done
$B ls -l /mnt/dataro/data/hmi8 /usr/lib/hmi8/applet /etc/vsomeip 2>&1 | $B head -80
$B ls -l /usr/lib/libEGL* /usr/lib/libGLES* /usr/lib/libgbm* /usr/lib/libwayland* /usr/lib/libramses* 2>&1 | $B head -80
$B echo '=== V10 CODING FILES ==='
$B find /etc /mnt/dataro -iname '*coding*' 2>/dev/null | $B head -80
export IDEMU_V17_PROFILE=g20lci

$B echo '=== V17 CODING PREP ==='
CF=/mnt/dataro/data/hmi8/MGU22_Coding.txt
if [ -f "$CF" ]; then
 $B echo V17_CODING_SOURCE_PRESENT=1
 $B sha256sum "$CF"
 $B echo '=== V17 FACTORY TXT BEGIN ==='
 $B cat "$CF"
 $B printf '\n%s\n' '=== V17 FACTORY TXT END ==='
 if [ "$IDEMU_V17_PROFILE" = g20lci ]; then
  # Exact values were observed in the original firmware text; replace only these two keys.
  # Do not claim that the native coding backend consumes this file.
  if [ "$($B grep -c '^[[:space:]]*"SERIES"[[:space:]]*:[[:space:]]*"Unbekannt"' "$CF")" = 1 ] && [ "$($B grep -c '^[[:space:]]*"LCI"[[:space:]]*:[[:space:]]*"disabled"' "$CF")" = 1 ] && $B grep -q '"G020LCI"' "$CF"; then
   $B sed -e 's/"SERIES"[[:space:]]*:[[:space:]]*"Unbekannt"/"SERIES":"G020LCI"/' -e 's/"LCI"[[:space:]]*:[[:space:]]*"disabled"/"LCI":"enabled"/' "$CF" >/tmp/v17-coding-test.txt
   if [ -s /tmp/v17-coding-test.txt ] && $B cp /tmp/v17-coding-test.txt "$CF"; then
    $B echo V17_TEXT_OVERRIDE_WRITTEN=1
    $B sha256sum "$CF"
    $B grep -E '^[[:space:]]*"(SERIES|LCI)"' "$CF"
   else $B echo V17_TEXT_OVERRIDE_FAILED=1; fi
  else $B echo V17_TEXT_OVERRIDE_SKIPPED_UNEXPECTED_FACTORY=1; fi
 fi
else $B echo V17_CODING_SOURCE_PRESENT=0; fi
$B echo '=== V17 CODING FILE INVENTORY BEGIN ==='
$B find /usr/share /usr/lib /etc /mnt/dataro -iname '*cafd*' -o -iname '*coding*' -o -iname '*variant*' 2>/dev/null | $B head -400
$B echo '=== V17 CODING FILE INVENTORY END ==='
$B echo '=== V10 START SERVICES (diagnostic root, not systemd) ==='
# DLT FIFO consumer mirrors the existing IDEmu x86 init; raw DLT is not printed.
if [ ! -e /run/dlt-files/dlt ]; then $B mkfifo /run/dlt-files/dlt; fi
if [ -p /run/dlt-files/dlt ]; then
 $B chmod 0666 /run/dlt-files/dlt
 (while :; do $B cat /run/dlt-files/dlt > /dev/null; $B sleep 1; done) &
fi
if [ -x /usr/bin/vsomeipd ]; then /usr/bin/vsomeipd >/tmp/v10-vsomeip.log 2>&1 & V=$!; else V=0; fi
$B sleep 5
if [ -x /usr/bin/CodingShmApp ]; then /usr/bin/CodingShmApp >/tmp/v10-coding.log 2>&1 & C=$!; else C=0; fi
$B sleep 5
$B echo "V10_SERVICES vsomeip=$V coding=$C"
$B ls -l /dev/shm /run/wayland 2>&1
if [ ! -f /tmp/idemu-gl/verified ]; then
 $B echo V10_UPLOAD_FAILED=1
 $B printf '%s%s\n' IDEMU_MGU21_ V10_DONE
 exit 1
fi
$B echo '=== V10 GRAPHICS BRIDGE ==='
export WAYLAND_DISPLAY=wayland-0
export IDEMU_WL_SIZE=2880x960
export IDEMU_INPUT=/dev/ttyS0
export LD_LIBRARY_PATH=/tmp/idemu-gl:$LD_LIBRARY_PATH
$B chmod 755 /tmp/idemu-gl/idemu-wl
$B chmod 666 /dev/ttyS1
/tmp/idemu-gl/idemu-wl >/tmp/v10-wl.log 2>&1 & W=$!
for i in 1 2 3 4 5 6 7 8 9 10; do
 [ -S /run/wayland/wayland-0 ] && break
 $B sleep 1
done
$B ls -l /run/wayland
if [ ! -S /run/wayland/wayland-0 ]; then
 $B echo V10_WAYLAND_FAILED=1
 $B cat /tmp/v10-wl.log
 $B printf '%s%s\n' IDEMU_MGU21_ V10_DONE
 exit 1
fi
$B echo V10_WAYLAND_READY=1
$B echo '=== V10 BRIDGE LOADER ==='
/lib/ld-linux-x86-64.so.2 --list /usr/bin/Hmi8 >/tmp/v10-loader.log 2>&1
L=$?
$B echo V10_BRIDGE_LOADER_RC=$L
$B grep -E 'libEGL|libGLES|not found|error' /tmp/v10-loader.log
if [ "$L" != 0 ] || ! $B grep -q '/tmp/idemu-gl/libEGL.so.1' /tmp/v10-loader.log || ! $B grep -q '/tmp/idemu-gl/libGLESv2.so.2' /tmp/v10-loader.log; then
 $B cat /tmp/v10-loader.log
 $B printf '%s%s\n' IDEMU_MGU21_ V10_DONE
 exit 1
fi
$B echo '=== V10 RELOCATION AUDIT (no Hmi8 main execution) ==='
# Use the glibc ldd -r mechanism. Exit status alone is insufficient: it can be zero with missing symbols.
for mode in after; do
 if [ "$mode" = before ]; then
  LD_TRACE_LOADED_OBJECTS=1 LD_WARN=yes LD_BIND_NOW=yes /usr/bin/Hmi8 >/tmp/v10-reloc-before.log 2>&1
 else
  LD_PRELOAD=/tmp/idemu-gl/libidemu-invalidate.so LD_TRACE_LOADED_OBJECTS=1 LD_WARN=yes LD_BIND_NOW=yes /usr/bin/Hmi8 >/tmp/v10-reloc-after.log 2>&1
 fi
 A=$?
 $B echo "V10_RELOC_${mode}_RC=$A"
 $B printf '%s%s\n' V10_RELOC_BEGIN_ "$mode"
 $B grep -Ei 'undefined symbol|not found|symbol lookup error|cannot be preloaded|error while loading|version .*not found' /tmp/v10-reloc-$mode.log | $B sort -u
 $B echo '--- trace library count ---'
 $B wc -l /tmp/v10-reloc-$mode.log
 $B grep -E 'libidemu-invalidate|libGLESv2|libEGL|libramses' /tmp/v10-reloc-$mode.log | $B head -30
 $B printf '%s%s\n' V10_RELOC_END_ "$mode"
done
if [ "$A" != 0 ] || $B grep -Eiq 'undefined symbol|not found|symbol lookup error|cannot be preloaded|error while loading|version .*not found' /tmp/v10-reloc-after.log; then
 $B echo V10_RELOCATION_FAILED=1
 $B printf '%s%s\n' IDEMU_MGU21_ V10_DONE
 exit 1
fi
$B echo V10_RELOCATION_OK=1
# Scope the preload to Hmi8 only. No general-purpose stub library, no fabricated drawing operations.

$B echo V15_INVENTORY_REUSED_FROM_V14=1
$B echo "V12_REQUIRE_SHM=${IDEMU_REQUIRE_SHM:-0}"
$B echo '=== V16 NATIVE BACKENDS (isolated guest, no hardware access) ==='
$B mkdir -p /tmp/v16-services /run/etc /run/variant /run/tmpfiles.d /run/dbus /var/run/dbus /var/data/pim /var/data/node0/node-state /run/lifecycle /run/nsm /var/run/nsm
# Use original config; no fabricated coding or variant values.
v16_wait() {
 i=0
 while [ ! -e "$1" ] && [ "$i" -lt "$2" ]; do $B sleep 1; i=$((i+1)); done
 [ -e "$1" ]
}
v16_start() {
 n=$1; shift
 if [ ! -x "$1" ]; then $B echo "V16_SERVICE_SKIP=$n absent=$1"; return; fi
 # Use original libs, not the graphics shim. Leave application identity to firmware config.
 (
  export LD_LIBRARY_PATH=/usr/lib:/lib:/usr/local/lib:/usr/lib64:/lib64
  unset LD_PRELOAD VSOMEIP_APPLICATION_NAME
  if [ -f /run/etc/variant.env ]; then
   # Only pass the two known scalar variant fields, not arbitrary shell code.
   v=$($B sed -n 's/^ECU=//p' /run/etc/variant.env | $B head -1)
   case "$v" in ''|*[!a-zA-Z0-9_-]*) :;; *) export ECU="$v";; esac
   v=$($B sed -n 's/^HWVAR=//p' /run/etc/variant.env | $B head -1)
   case "$v" in ''|*[!a-zA-Z0-9_-]*) :;; *) export HWVAR="$v";; esac
  fi

  # Service config in V16 proves mediaapp accepts highf / 21; pass only these known keys.
  for key in MGUVAR HWGEN HWREV; do
   v=$($B sed -n "s/^$key=//p" /run/etc/variant.env 2>/dev/null | $B head -1)
   case "$v" in ''|*[!a-zA-Z0-9_-]*) :;; *) export "$key=$v";; esac
  done
  if [ "$IDEMU_V17_PROFILE" = g20lci ] && [ "$n" != variant ]; then
   export MGUVAR=highf HWGEN=21
  fi
  exec "$@"
 ) >/tmp/v16-services/$n.log 2>&1 &
 p=$!; $B echo "$p" >/tmp/v16-services/$n.pid
 $B echo "V16_SERVICE_LAUNCHED=$n pid=$p"
}
# Original runvariantp unit, then original dependent applications.
v16_start variant /usr/bin/runtimevariantprovider --tmpfiles_config=config_ro,config_rw
v16_start nsm /usr/bin/NodeStateManager --bootloader
v16_start persod /usr/bin/persod --ecu=mgu
# timemand is present; start with its default CLI as an exploratory probe.
v16_start timemand /usr/bin/timemand
if [ -x /usr/bin/dbus-daemon ]; then
 if [ ! -S /run/dbus/system_bus_socket ] && [ ! -S /var/run/dbus/system_bus_socket ]; then
  v16_start dbus_system /usr/bin/dbus-daemon --system --nofork --nopidfile --print-address=1
 fi
 if [ -f /etc/dbus-1/connectivity.conf ]; then
  v16_start dbus_conn /usr/bin/dbus-daemon --config-file=/etc/dbus-1/connectivity.conf --nofork --nopidfile --print-address=1
 fi
fi
if v16_wait /run/etc/variant.env 4; then
 $B echo V16_VARIANT_ENV_PRESENT=1
 $B head -c 4096 /run/etc/variant.env; $B echo
else $B echo V16_VARIANT_ENV_PRESENT=0; fi
v16_start dataprivacyd /usr/bin/dataprivacyd
v16_start mediaapp /usr/bin/mediaapp -v /etc/mediaconfig/mediaapp_variant_select.xml -i MAPP
# Real connectivity bus address, not a guessed socket.
if [ -f /tmp/v16-services/dbus_conn.log ]; then
 i=0; addr=
 while [ "$i" -lt 3 ]; do
  addr=$($B grep '^unix:' /tmp/v16-services/dbus_conn.log | $B head -1)
  [ -n "$addr" ] && break
  $B sleep 1; i=$((i+1))
 done
 if [ -n "$addr" ]; then
  export DBUS_SESSION_BUS_ADDRESS="$addr" COMMONAPI_CONFIG=/etc/conn_commonapi.ini COMMONAPI_DBUS_CONFIG=/etc/conn_commonapi-dbus.ini
  $B echo "V16_CONNECTIVITY_BUS=$addr"
  v16_start devicemanager /usr/bin/devicemanager
  v16_start telephonymanager /usr/bin/telephonymanager
  unset DBUS_SESSION_BUS_ADDRESS COMMONAPI_CONFIG COMMONAPI_DBUS_CONFIG
 else $B echo V16_CONNECTIVITY_BUS_UNAVAILABLE=1; fi
fi
# PIM loader failed in V14. No attempt to fake its missing library.
$B echo V16_SERVICE_SKIP=pim_missing_library_v14
$B echo '=== V16 BACKENDS STARTED; HMI follows ==='
$B echo '=== V10 HMI EXEC (experimental ID7 graphics bridge) ==='
if [ "$IDEMU_V17_PROFILE" = g20lci ]; then export MGUVAR=highf HWGEN=21; fi
LD_PRELOAD=/tmp/idemu-gl/libidemu-invalidate.so /usr/bin/Hmi8 -ap=/usr/lib/hmi8/applet -ro=/mnt/dataro/data/hmi8 -ibaroot=/mnt/iba/ibaroot -rsurn=/var/opt/public/sps/sps_rsu/releasenotes -nfsrw=/mnt/share/hmi -bsc -lm=ramses_thread >/tmp/v10-hmi.log 2>&1 &
H=$!
$B rm -f /tmp/idemu-gl/finish
$B echo "V10_HMI_PID=$H"
# Host sends finish only after menu observation; hard fallback for a broken control path.
R=
elapsed=0
while [ "$elapsed" -lt 330 ]; do
 if [ ! -r /proc/$H/status ]; then wait "$H"; R=$?; $B echo "V10_HMI_EXIT=$R"; break; fi
 state=$($B grep '^State:' /proc/$H/status)
 case "$state" in *'Z (zombie)'*) wait "$H"; R=$?; $B echo "V10_HMI_EXIT=$R"; break;; esac
 if [ -f /tmp/idemu-gl/finish ]; then
  $B echo V15_FINISH_RECEIVED=1
  $B grep -E '^(Name|State|VmRSS|Threads):' /proc/$H/status
  break
 fi
 if [ "$elapsed" -eq 10 ] || [ $((elapsed % 30)) -eq 0 ]; then
  $B echo "V10_HMI_SAMPLE elapsed=$elapsed"
  $B grep -E '^(Name|State|VmRSS|Threads):' /proc/$H/status
  $B tail -n 8 /tmp/v10-wl.log
  $B tail -n 12 /tmp/v10-hmi.log
 fi
 $B sleep 2
 elapsed=$((elapsed+2))
done
if [ -z "$R" ]; then $B echo 'V10_HMI_ALIVE_AT_END=1'; fi
$B echo '=== V16 BACKEND RESULTS BEGIN ==='
for f in /tmp/v16-services/*.pid; do
 [ -f "$f" ] || continue
 n=${f##*/}; n=${n%.pid}; p=$($B cat "$f")
 if [ -r /proc/$p/status ]; then
  $B echo "V16_SERVICE_STATUS=$n pid=$p"
  $B grep -E '^(Name|State|VmRSS|Threads):' /proc/$p/status
 else $B echo "V16_SERVICE_EXITED=$n pid=$p"; fi
 if [ -f /tmp/v16-services/$n.log ]; then
  $B echo "--- backend=$n"; $B wc -c /tmp/v16-services/$n.log
  $B tail -c 5000 /tmp/v16-services/$n.log; $B echo
 fi
done
$B echo '--- variant paths ---'
$B find /run/variant /run/etc /run/tmpfiles.d -maxdepth 3 2>/dev/null | $B head -100
if [ -f /run/etc/variant.env ]; then $B head -c 4096 /run/etc/variant.env; $B echo; fi
$B echo '--- coding header (read only) ---'
$B od -An -v -tx1 -N 64 /dev/shm/rawcodingdata 2>&1
$B ls -l /tmp/vsomeip* /run/dbus /var/run/dbus 2>&1 | $B head -100
$B echo '--- factory coding / app registration files ---'
for f in /etc/nsm_fake_coding /mnt/dataro/data/hmi8/MGU22_Coding.txt; do
 if [ -f "$f" ]; then $B echo "--- $f"; $B head -c 8192 "$f"; $B echo; fi
done
$B echo '=== V16 BACKEND RESULTS END ==='

$B echo '=== V17 NATIVE CODING BEGIN ==='
$B ls -l /dev/shm /usr/lib/libcod* /usr/lib/libcoding* 2>&1
if [ -r /dev/shm/rawcodingdata ]; then
 $B echo RAWCODING_HEADER_HEX
 $B dd if=/dev/shm/rawcodingdata bs=64 count=1 2>/dev/null | $B od -x
 $B sha256sum /dev/shm/rawcodingdata
fi
for n in mediaapp variant; do
 f=/tmp/v16-services/$n.pid
 if [ -f "$f" ]; then
  p=$($B cat "$f")
  $B echo "V17_ENV_$n pid=$p"
  if [ -r /proc/$p/environ ]; then $B tr '\000' '\n' </proc/$p/environ | $B grep -E '^(MGUVAR|HWGEN|HWREV)='; fi
 fi
done
$B echo '=== V17 NATIVE CODING END ==='
$B echo '=== V10 SERVICE AND HMI LOGS ==='
for f in /tmp/v10-vsomeip.log /tmp/v10-coding.log /tmp/v10-wl.log /tmp/v10-hmi.log; do
 if [ -f "$f" ]; then $B echo "--- $f"; $B wc -c "$f"; $B head -c 48000 "$f"; $B echo; $B tail -c 120000 "$f"; $B echo; fi
 done
$B echo '=== V14 APP BACKEND / HMI WARNINGS ==='
$B grep -Ei 'not available|unavailable|not found|failed|error|timeout|unregistered|coding|proxy.*(connect|avail)' /tmp/v10-hmi.log 2>/dev/null | $B head -140
$B echo '=== V14 APP BACKEND / HMI WARNINGS TAIL ==='
$B grep -Ei 'not available|unavailable|not found|failed|error|timeout|unregistered|coding|proxy.*(connect|avail)' /tmp/v10-hmi.log 2>/dev/null | $B tail -100
$B echo '=== V10 PROCESS / KERNEL ==='
$B ps 2>&1 | $B head -80
$B dmesg | $B tail -100
$B ls -l /dev/shm /run/wayland /tmp/vsomeip* 2>&1 | $B head -80
# Marker only emitted after all report content. Host closes the disposable VM.
$B printf '%s%s\n' IDEMU_MGU21_ V10_DONE
