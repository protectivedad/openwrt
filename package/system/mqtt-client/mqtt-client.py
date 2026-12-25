#!/usr/bin/micropython

import sys
import ssl
import time
import signal
import os
import gc
import select
import pyb

from umqtt.simple import MQTTClient

PID = "/run/mqtt-client.pid"
KEEPALIVE = 30
KEEPALIVE_MS = KEEPALIVE * 1000

connected = False
section = sys.argv[1]

def read_config():
	target = "mqtt-client/" + section
	data = {}
	in_target = False

	with open("/etc/config/mqtt-client") as f:
		for line in f:
			line = line.strip()
			if not line or line.startswith("#"):
				continue
			if line.startswith("config "):
				parts = line.split()
				if len(parts) >= 3:
					current = f"{parts[1]}/{parts[2].strip(chr(39) + chr(34))}"
					if in_target:
						break
					in_target = (current == target)
				else:
					if in_target:
						break
					in_target = False
			elif in_target and line.startswith("option "):
				parts = line.split(None, 2)
				if len(parts) == 3:
					data[parts[1]] = parts[2].strip("'\"")
	return data

def is_uhttpd_running():
	try:
		for entry in os.listdir("/proc"):
			if entry[0].isdigit():
				try:
					with open("/proc/" + entry + "/comm", "rb") as f:
						if f.read(7) == b"uhttpd\n":
							return True
				except OSError:
					pass
	except OSError:
		pass
	return False

def wait_uhttpd(expected, timeout_ms=2000):
	deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
	while is_uhttpd_running() != expected:
		if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
			break
		time.sleep_ms(50)

def publish_relay():
	try:
		with open("/sys/class/gpio/relay/value", "rb") as f:
			state = b"ON" if f.read(1) == b"1" else b"OFF"
		c.publish(POWER_STAT, state)
	except OSError:
		pass

def publish_led_enable():
	try:
		with open("/tmp/led-enable", "rb") as f:
			state = b"CLOSED" if f.read(1) == b"1" else b"OPEN"
	except OSError:
		state = b"OPEN"
	c.publish(LEDEN_STAT, state)

def indicate_https():
	if is_uhttpd_running():
		https_signal.on()
	else:
		https_signal.off()

def publish_https():
	if is_uhttpd_running():
		c.publish(HTTPS_STAT, b"ON")
		https_signal.on()
	else:
		c.publish(HTTPS_STAT, b"OFF")
		https_signal.off()

def control_https(value):
	gc.collect()
	v = value.upper()
	if v == b"ON":
		e = os.system("/etc/init.d/uhttpd start")
		wait_uhttpd(True)
	elif v == b"OFF":
		e = os.system("/etc/init.d/uhttpd stop")
		wait_uhttpd(False)
	else:
		print("Unknown command for https:", value)
	publish_https()
	gc.collect()

def sub_cb(topic, msg):
	m = msg.upper()

	if topic == POWER_CMND:
		if m == b"ON":
			os.system("relay_control.sh 1")
		elif m == b"OFF":
			os.system("relay_control.sh 0")
		elif m == b"TOGGLE":
			os.system("relay_control.sh")
		else:
			print("Unknown msg:", topic, msg)

	elif topic == LEDEN_CMND:
		if m == b"CLOSED":
			os.system("brightness_control.sh 1")
		elif m == b"OPEN":
			os.system("brightness_control.sh 0")
		elif m == b"TOGGLE":
			os.system("brightness_control.sh")
		else:
			print("Unknown msg:", topic, msg)

	elif topic == HTTPS_CMND:
		control_https(m)

	else:
		print("Unknown topic:", topic, msg)

	gc.collect()

def publish(signum):
	if not connected:
		return
	publish_https()
	publish_relay()
	publish_led_enable()
	gc.collect()

def connect():
	global connected
	connected = False
	mqtts_signal.on()
	while 1:
		try:
			gc.collect()
			c.connect(clean_session=True)
			c.subscribe(POWER_CMND)
			c.subscribe(LEDEN_CMND)
			c.subscribe(HTTPS_CMND)
			c.publish(LWT_TOPIC, b"ON", retain=True, qos=1)
			break
		except KeyboardInterrupt:
			raise;
		except Exception:
			time.sleep(1)
	mqtts_signal.off()
	gc.collect()
	connected = True

def reconnect():
	global connected
	connected = False
	try:
		poller.unregister(c.sock)
	except Exception:
		pass
	gc.collect()
	try:
		c.connect(clean_session=False)
	except KeyboardInterrupt:
		raise
	except Exception:
		connect()
	connected = True
	poller.register(c.sock, select.POLLIN)

def program_exit(signum):
	global connected
	try:
		os.remove(PID)
	except OSError:
		pass

	if connected:
		control_https(b"ON")
		try:
			c.disconnect()
		except Exception:
			pass
		mqtts_signal.on()
		connected = False
	sys.exit(0)

try:
	with open(PID, "r") as f:
		oldpid = int(f.read().strip())
	print("Killing old mqtt-client")
	try:
		os.kill(oldpid, signal.SIGTERM)
		time.sleep(0.5)
	except OSError:
		pass
except OSError:
	print("No old mqtt-client")

with open(PID, "w") as f:
	f.write(str(os.getpid()))
signal.signal(signal.SIGTERM, program_exit)

try:
	https_signal = pyb.LED("normal:status")
except Exception:
	try:
		https_signal = pyb.LED("alert:status")
	except Exception:
		pass
indicate_https()

try:
	mqtts_signal = pyb.LED("alert:status")
	mqtts_signal.on()
except Exception:
	pass

# SIGUSR1 - publish
signal.signal(16, publish)

secrets = read_config()
client_bytes = secrets["client"].encode()

LWT_TOPIC = b"tele/" + client_bytes + b"/LWT"
POWER_CMND = b"cmnd/" + client_bytes + b"/POWER"
POWER_STAT = b"stat/" + client_bytes + b"/POWER"
LEDEN_CMND = b"cmnd/" + client_bytes + b"/LEDENABLE"
LEDEN_STAT = b"stat/" + client_bytes + b"/LEDENABLE"
HTTPS_CMND = b"cmnd/" + client_bytes + b"/HTTPS"
HTTPS_STAT = b"stat/" + client_bytes + b"/HTTPS"

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.load_verify_locations(cafile=secrets["ca"])
ctx.check_hostname = True

c = MQTTClient(
	client_id=client_bytes,
	server=secrets["host"],
	port=int(secrets["port"]),
	user=client_bytes,
	password=secrets["password"].encode(),
	keepalive=KEEPALIVE,
	ssl=ctx)

c.set_callback(sub_cb)
c.set_last_will(LWT_TOPIC, b"OFF", retain=False, qos=1)

del secrets
gc.collect()

connect()
publish_relay()
publish_led_enable()
control_https(b"OFF")

poller = select.poll()
poller.register(c.sock, select.POLLIN)

last_ping = time.ticks_ms()

while True:
	try:
		now = time.ticks_ms()
		elapsed = time.ticks_diff(now, last_ping)
		wait_ms = KEEPALIVE_MS - elapsed

		if wait_ms <= 0:
			c.ping()
			last_ping = time.ticks_ms()
			wait_ms = KEEPALIVE_MS

		events = poller.poll(wait_ms)
		if events:
			c.check_msg()

	except KeyboardInterrupt:
		break
	except OSError as e:
		if e.args and e.args[0] == 4:  # EINTR from SIGUSR1 (physical button)
			continue
		reconnect()
		last_ping = time.ticks_ms()
	except Exception:
		reconnect()
		last_ping = time.ticks_ms()

program_exit(signal.SIGTERM)
