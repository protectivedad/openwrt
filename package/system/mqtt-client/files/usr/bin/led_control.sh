#!/bin/sh

RELAY=/sys/class/gpio/relay/value
LED_ENABLE=/tmp/led-enable
ON_RELAY=/sys/class/leds/on:relay/brightness
OFF_RELAY=/sys/class/leds/off:relay/brightness
PIDFILE=/var/run/mqtt-client.pid

read on < "${RELAY}"
read en < "${LED_ENABLE}"
echo $((${on} & ${en})) > "${ON_RELAY}"
[ -f "${OFF_RELAY}" ] && echo $((! ${on})) > "${OFF_RELAY}"
[ -f "${PIDFILE}" ] && { read pid < "${PIDFILE}"; kill -USR1 "$pid" 2>/dev/null; }

exit 0

