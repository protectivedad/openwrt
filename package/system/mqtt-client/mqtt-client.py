#!/usr/bin/micropython

import sys
import ssl
import time
import signal
import os
import gc
import select

from umqtt.simple import MQTTClient

KEEPALIVE = 30
KEEPALIVE_MS = KEEPALIVE * 1000

connected = False
need_publish = False
last_rx = 0
section = sys.argv[1]

class SysfsLED:
	def __init__(self, name):
		p = "/sys/class/leds/" + name + "/brightness"
		try:
			os.stat(p)
			self.path = p
		except OSError:
			self.path = None

	def set(self, state):
		if self.path:
			try:
				with open(self.path, "wb") as f:
					f.write(b"1" if state else b"0")
			except OSError:
				pass

normal_led = SysfsLED("normal:status")
alert_led = SysfsLED("alert:status")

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
					current = parts[1] + "/" + parts[2].strip("'\"")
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

def update_leds(uhttpd_up=None):
	if uhttpd_up is None:
		uhttpd_up = is_uhttpd_running()

	if normal_led.path:
		normal_led.set(uhttpd_up)
		alert_led.set(not connected)
	else:
		alert_led.set(uhttpd_up or (not connected))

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

def publish_https():
	up = is_uhttpd_running()
	c.publish(HTTPS_STAT, b"ON" if up else b"OFF")
	update_leds(up)

def control_https(value):
	gc.collect()
	v = value.upper()
	if v == b"ON":
		os.system("/etc/init.d/uhttpd start")
		wait_uhttpd(True)
	elif v == b"OFF":
		os.system("/etc/init.d/uhttpd stop")
		wait_uhttpd(False)
	if connected:
		publish_https()
	else:
		update_leds()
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
	elif topic == LEDEN_CMND:
		if m == b"CLOSED":
			os.system("brightness_control.sh 1")
		elif m == b"OPEN":
			os.system("brightness_control.sh 0")
		elif m == b"TOGGLE":
			os.system("brightness_control.sh")
	elif topic == HTTPS_CMND:
		control_https(m)
	gc.collect()

def publish_all():
	if not connected:
		return
	publish_https()
	publish_relay()
	publish_led_enable()
	gc.collect()

def sigusr1_handler(signum):
	global need_publish
	need_publish = True

def close_sock():
	if getattr(c, "sock", None):
		try:
			poller.unregister(c.sock)
		except Exception:
			pass
		try:
			c.sock.close()
		except Exception:
			pass
		c.sock = None

def connect():
	global connected, last_rx
	connected = False
	update_leds()
	while True:
		try:
			close_sock()
			gc.collect()
			c.connect(clean_session=True)
			c.subscribe(POWER_CMND)
			c.subscribe(LEDEN_CMND)
			c.subscribe(HTTPS_CMND)
			c.publish(LWT_TOPIC, b"ON", retain=True, qos=1)
			break
		except KeyboardInterrupt:
			raise
		except Exception:
			close_sock()
			gc.collect()
			time.sleep(2)
	connected = True
	last_rx = time.ticks_ms()
	update_leds()
	gc.collect()
	poller.register(c.sock, select.POLLIN)

def program_exit(signum):
	global connected
	connected = False
	close_sock()
	os.system("/etc/init.d/uhttpd start")
	update_leds(True)
	sys.exit(0)

signal.signal(signal.SIGTERM, program_exit)
signal.signal(getattr(signal, "SIGUSR1", 10), sigusr1_handler)

update_leds()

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
	ssl=ctx,
)

c.set_callback(sub_cb)
c.set_last_will(LWT_TOPIC, b"OFF", retain=False, qos=1)

del secrets
gc.collect()

poller = select.poll()
connect()
publish_relay()
publish_led_enable()
control_https(b"OFF")

last_ping = time.ticks_ms()

while True:
	try:
		if need_publish:
			need_publish = False
			publish_all()

		now = time.ticks_ms()
		if time.ticks_diff(now, last_rx) > (KEEPALIVE_MS * 2):
			raise OSError("Ping timeout")

		wait_ms = KEEPALIVE_MS - time.ticks_diff(now, last_ping)
		if wait_ms <= 0:
			c.ping()
			last_ping = time.ticks_ms()
			wait_ms = KEEPALIVE_MS

		events = poller.poll(wait_ms)
		if events:
			c.check_msg()
			last_rx = time.ticks_ms()

	except KeyboardInterrupt:
		break
	except OSError as e:
		if e.args and e.args[0] == 4:  # EINTR from SIGUSR1
			continue
		connect()
		last_ping = time.ticks_ms()
	except Exception:
		connect()
		last_ping = time.ticks_ms()

program_exit(signal.SIGTERM)
