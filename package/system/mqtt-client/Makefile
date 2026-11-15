# SPDX-License-Identifier: GPL-2.0-only
#
# Copyright (C) 2013-2021 OpenWrt.org

include $(TOPDIR)/rules.mk

PKG_NAME:=mqtt-client
PKG_RELEASE:=1

PKG_BUILD_DIR := $(BUILD_DIR)/$(PKG_NAME)

include $(INCLUDE_DIR)/package.mk

define Package/mqtt-client
  SECTION:=utils
  CATEGORY:=Base system
  DEPENDS:= \
	+@BUSYBOX_CONFIG_UDHCPD \
	+@BUSYBOX_CONFIG_INOTIFYD \
	+kmod-gpio-button-hotplug \
	+micropython-mbedtls \
	+zram-swap +uci
  TITLE:=MQTT Client Libraries
  PKGARCH:=all
endef

define Package/mqtt-client/description
 A set of micropython libraries and scripts that allow MQTT client
 to connect to a MQTTS broker for control and publishing data.
endef

define Package/mqtt-client/conffiles
/etc/config/mqtt-client
/etc/ca.der
/etc/ca.crt
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)/lib
	cp $(CURDIR)/mqtt-client.py $(PKG_BUILD_DIR)/
	cp -a $(CURDIR)/lib/* $(PKG_BUILD_DIR)/lib/
endef

define Build/Configure
endef

MPY_CROSS:=$(STAGING_DIR)/host/lib/micropython/mpy-cross/build/mpy-cross
define Build/Compile
	$(MPY_CROSS) \
		$(PKG_BUILD_DIR)/mqtt-client.py
	find $(PKG_BUILD_DIR)/lib -name '*.py' -exec $(MPY_CROSS) {} \; || true
	find $(PKG_BUILD_DIR)/lib -name '*.mpy' | sed 's/\.mpy/.py/' | xargs -r rm -f
endef

define Package/mqtt-client/install
	$(CP) ./files/* $(1)/
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/mqtt-client.mpy $(1)/usr/bin/
	$(INSTALL_DIR) $(1)/usr/lib/micropython
	$(CP) $(PKG_BUILD_DIR)/lib/* $(1)/usr/lib/micropython
endef

define Package/mqtt-client/postinst
#!/bin/sh
if [ -n "$${IPKG_INSTROOT}" ]; then
	mv -f "$${IPKG_INSTROOT}/usr/share/mqtt-client/failsafe.button" "$${IPKG_INSTROOT}/etc/rc.button/failsafe"
	chmod 0755 "$${IPKG_INSTROOT}/etc/rc.button/failsafe"
fi
exit 0
endef

$(eval $(call BuildPackage,mqtt-client))
