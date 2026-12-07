PS4 Googlebook / ACK 6.18.21 GPU bring-up batch
Apply after core + 0002 + 0003 + 0004. Do not apply to pristine ACK.
0005: Sony interrupt-domain selector (no global IOMMU bypass).
0006: source foundation and ASIC IDs.
0007: candidate render/graphics and GART integration.
0008: legacy DCE HDMI bridge and connector integration.
0009: targeted ACK API fixes, IRQ lock, cursor sizing.
All five passed sequential git apply --check against the local source tree.
No compilation was performed here (flex and bison absent). This is a first-pass
source port, not verified rendering. Shared changes were selected from the
reference diff, and may require further API/semantic correction. Video decode
and encode are deliberately not enabled on PS4 ASICs in this batch. Firmware,
Baikal IOMMU runtime behavior, Android KMI and Android HAL remain unverified.
Do not boot this on hardware until reviewed, compiled and recovery is available.
Run from the core-patched ACK source tree: bash <this directory>/build-gpu.sh
Keep milestone-1 bzImage, .config and source snapshot separately.
