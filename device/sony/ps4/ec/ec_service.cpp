// Native binder service for vendor.google.desktop.IEcExecutor (version 2) on the PlayStation 4.
//
// The wire format follows the AIDL NDK convention: every reply starts with a status header, and
// transaction codes 1..21 are the interface methods in declaration order. Calls without PS4
// hardware behind them answer EX_UNSUPPORTED_OPERATION.

#include <android/binder_ibinder.h>
#include <android/binder_manager.h>
#include <android/binder_parcel.h>
#include <android/binder_process.h>
#include <android/binder_status.h>
#include <android/log.h>

#include <cerrno>
#include <cstring>

#include "ec_core.h"

namespace {

constexpr const char* kDescriptor = "vendor.google.desktop.IEcExecutor";
constexpr const char* kInstance = "vendor.google.desktop.IEcExecutor/default";
constexpr int32_t kInterfaceVersion = 2;
constexpr const char* kInterfaceHash = "2dfc14cf19e97a887f17030ea7a15ed2944e9b48";

constexpr transaction_code_t kGetThermalInfos = 9;
constexpr transaction_code_t kSetLedColor = 13;
constexpr transaction_code_t kLastMethod = 21;
constexpr transaction_code_t kGetInterfaceHash = 0xfffffe;
constexpr transaction_code_t kGetInterfaceVersion = 0xffffff;

binder_status_t writeStatus(AParcel* out, AStatus* status) {
    binder_status_t rc = AParcel_writeStatusHeader(out, status);
    AStatus_delete(status);
    return rc;
}

binder_status_t writeResult(AParcel* out, ps4ec::Result result) {
    switch (result) {
        case ps4ec::Result::Ok:
            return writeStatus(out, AStatus_newOk());
        case ps4ec::Result::Unsupported:
            return writeStatus(out, AStatus_fromExceptionCodeWithMessage(
                                            EX_UNSUPPORTED_OPERATION, "not available on this hardware"));
        default:
            return writeStatus(out, AStatus_fromServiceSpecificError(EIO));
    }
}

binder_status_t writeThermalElement(AParcel* parcel, const void* arrayData, size_t index) {
    const auto& info = static_cast<const ps4ec::ThermalInfo*>(arrayData)[index];
    binder_status_t rc = AParcel_writeInt32(parcel, 1);  // non-null
    if (rc != STATUS_OK) return rc;
    const int32_t start = AParcel_getDataPosition(parcel);
    rc = AParcel_writeInt32(parcel, 0);  // size, patched below
    if (rc != STATUS_OK) return rc;
    rc = AParcel_writeInt32(parcel, info.temperatureMilliCelsius);
    if (rc != STATUS_OK) return rc;
    rc = AParcel_writeString(parcel, info.sensorType.c_str(), static_cast<int32_t>(info.sensorType.size()));
    if (rc != STATUS_OK) return rc;
    const int32_t end = AParcel_getDataPosition(parcel);
    AParcel_setDataPosition(parcel, start);
    AParcel_writeInt32(parcel, end - start);
    AParcel_setDataPosition(parcel, end);
    return STATUS_OK;
}

void* onCreate(void* args) { return args; }
void onDestroy(void*) {}

binder_status_t onTransact(AIBinder* binder, transaction_code_t code, const AParcel* in, AParcel* out) {
    auto* core = static_cast<ps4ec::EcCore*>(AIBinder_getUserData(binder));

    switch (code) {
        case kGetInterfaceVersion: {
            binder_status_t rc = writeStatus(out, AStatus_newOk());
            return rc != STATUS_OK ? rc : AParcel_writeInt32(out, kInterfaceVersion);
        }
        case kGetInterfaceHash: {
            binder_status_t rc = writeStatus(out, AStatus_newOk());
            return rc != STATUS_OK ? rc : AParcel_writeString(out, kInterfaceHash,
                                                              static_cast<int32_t>(strlen(kInterfaceHash)));
        }
        case kGetThermalInfos: {
            std::vector<ps4ec::ThermalInfo> infos;
            ps4ec::Result result = core->getThermalInfos(&infos);
            if (result != ps4ec::Result::Ok) return writeResult(out, result);
            binder_status_t rc = writeStatus(out, AStatus_newOk());
            if (rc != STATUS_OK) return rc;
            return AParcel_writeParcelableArray(out, infos.data(), static_cast<int32_t>(infos.size()),
                                                writeThermalElement);
        }
        case kSetLedColor: {
            int32_t name = 0;
            int32_t color = 0;
            binder_status_t rc = AParcel_readInt32(in, &name);
            if (rc != STATUS_OK) return rc;
            rc = AParcel_readInt32(in, &color);
            if (rc != STATUS_OK) return rc;
            return writeResult(out, core->setLedColor(name, color));
        }
        default:
            if (code >= FIRST_CALL_TRANSACTION && code <= kLastMethod) {
                return writeResult(out, ps4ec::Result::Unsupported);
            }
            return STATUS_UNKNOWN_TRANSACTION;
    }
}

}  // namespace

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(2);
    ABinderProcess_startThreadPool();

    static ps4ec::EcCore core;
    AIBinder_Class* cls = AIBinder_Class_define(kDescriptor, onCreate, onDestroy, onTransact);
    if (cls == nullptr) return 1;
    AIBinder* binder = AIBinder_new(cls, &core);
    if (binder == nullptr) return 1;

    if (AServiceManager_addService(binder, kInstance) != STATUS_OK) {
        __android_log_print(ANDROID_LOG_ERROR, "ps4-ec-executor", "failed to register %s", kInstance);
        return 1;
    }
    ABinderProcess_joinThreadPool();
    return 1;
}
