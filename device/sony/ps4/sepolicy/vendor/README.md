# BOOT28 PS4 SELinux policy status

There are no PS4-specific allow rules in this scaffold. Do not add broad rules
to suppress AVCs. Preserve AVC records during the development boot and add a
minimal rule only after the process domain, object label, and denied operation
are identified from logs.

Development permissive mode belongs in the disposable userdebug boot arguments
(`bootargs/ps4-userdebug.args`), not in a global product property. A future
release configuration must omit that fragment and pass policy validation in
enforcing mode. Neither mode has been verified on a PS4 image yet.
