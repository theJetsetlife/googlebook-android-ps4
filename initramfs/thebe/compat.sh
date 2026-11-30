#!/bin/sh

# ChromeOS compatibility helpers retained from the previously tested initramfs.

initramfs_quiet=false

quiet_mode() {
	[ "${initramfs_quiet:-false}" = 'true' ]
}

kernel_msg_lvl() {
	if [ -w /dev/kmsg ]; then
		_klvl="$1"
		shift
		printf '<%s>[initramfs-ps4]: %s\n' "${_klvl}" "$*" > /dev/kmsg
	fi
	return 0
}

kernel_msg() {
	kernel_msg_lvl 6 "$*"
}

einfo() {
	kernel_msg_lvl 6 "${*}"
	quiet_mode && return 0
	echo -ne "\033[1;30m>\033[0;36m>\033[1;36m> \033[0m${*}\n"
}

eerror() {
	kernel_msg_lvl 3 "${*}"
	echo -ne "\033[1;30m>\033[0;31m>\033[1;31m> ${*}\033[0m\n" >&2
}

has_cmdline() {
	local option="$1"
	[ -n "${option}" ] || return 1

	for i in $(cat /proc/cmdline); do
		case "${i}" in
			initramfs=*)
				local value
				value=$(get_opt "$i")
				local old_ifs="${IFS}"
				IFS=','
				for item in ${value}; do
					if [ "${item}" = "${option}" ]; then
						IFS="${old_ifs}"
						return 0
					fi
				done
				IFS="${old_ifs}"
			;;
		esac
	done
	return 1
}

get_opt() {
	echo "${*#*=}"
}

ps4_change_led() {
	local led_base='/sys/class/leds'
	local color="${1:-}"
	local led_path led_color target

	if [ -z "${color}" ]; then
		return 2
	fi

	target=''
	for led_path in "${led_base}"/ps4:*:status/brightness; do
		[ -e "${led_path}" ] || continue
		led_color=${led_path##*/ps4:}
		led_color=${led_color%:status/brightness}
		if [ "${led_color}" = "${color}" ]; then
			target="${led_path}"
			break
		fi
	done
	if [ -z "${target}" ]; then
		kernel_msg_lvl 7 "LED: no ${color} status LED found"
		return 1
	fi

	for led_path in "${led_base}"/ps4:*:status/brightness; do
		[ -w "${led_path}" ] || continue
		printf '0\n' > "${led_path}" || return 1
	done
	sleep 1
	printf '255\n' > "${target}"
	kernel_msg_lvl 7 "LED: set to ${color}"
}

boot_newroot() {
	init="${init:-/sbin/init}"
	einfo "Switching root to /newroot and executing ${init}."

	if ! [ -e "/newroot/${init}" ]; then
		die "There is no executable '/newroot/${init}'."
	fi
	if ! [ -x "/newroot/${init}" ]; then
		die "This is not bootable, you probably extracted this wrong."
	fi

	kernel_msg "Executing switch_root /newroot ${init}"
	exec env -i \
		TERM="${TERM:-linux}" \
		PATH="${PATH:-/bin:/sbin:/usr/bin:/usr/sbin}" \
		switch_root /newroot "${init}"
}
