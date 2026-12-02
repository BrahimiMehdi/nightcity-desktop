#!/bin/bash
# usage: gpu.sh util|temp|mem|memtotal — caches one nvidia-smi query for 2s.
# If the driver is broken (e.g. kernel/userspace version mismatch before a reboot),
# back off for 10 minutes instead of hammering nvidia-smi.
C=/tmp/conky-cyber-gpu; FAIL=/tmp/conky-cyber-gpu.fail
now=$(date +%s)
if [ -f $FAIL ] && [ $(( now - $(stat -c %Y $FAIL) )) -lt 600 ]; then
  echo "0,--,--,--" > $C
elif [ ! -f $C ] || [ $(( now - $(stat -c %Y $C) )) -ge 2 ]; then
  if timeout 3 nvidia-smi --query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total --format=csv,noheader,nounits 2>/dev/null | tr -d ' ' > $C.$$.tmp && grep -qE '^[0-9]+,' $C.$$.tmp; then
    mv $C.$$.tmp $C; rm -f $FAIL
  else
    rm -f $C.$$.tmp; echo "0,--,--,--" > $C; touch $FAIL
  fi
fi
IFS=, read u t m mt < $C
case $1 in
  util) [ "$t" = "--" ] && echo -- || echo $u;;
  temp) echo $t;;
  mem) [ "$m" = "--" ] && echo -- || awk "BEGIN{printf \"%.1f\", $m/1024}";;
  memtotal) [ "$mt" = "--" ] && echo -- || awk "BEGIN{printf \"%.0f\", $mt/1024}";;
esac
