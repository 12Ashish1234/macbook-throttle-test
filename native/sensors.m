#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

// Private IOHIDEventSystemClient declarations for Apple Silicon die temperatures
typedef struct __IOHIDEventSystemClient *IOHIDEventSystemClientRef;
typedef struct __IOHIDServiceClient *IOHIDServiceClientRef;
typedef struct __IOHIDEvent *IOHIDEventRef;

extern IOHIDEventSystemClientRef IOHIDEventSystemClientCreate(CFAllocatorRef allocator);
extern int IOHIDEventSystemClientSetMatching(IOHIDEventSystemClientRef client, CFDictionaryRef match);
extern CFArrayRef IOHIDEventSystemClientCopyServices(IOHIDEventSystemClientRef client);
extern CFTypeRef IOHIDServiceClientCopyProperty(IOHIDServiceClientRef service, CFStringRef key);
extern IOHIDEventRef IOHIDServiceClientCopyEvent(IOHIDServiceClientRef service, int64_t type, int32_t options, int64_t timeout);
extern double IOHIDEventGetFloatValue(IOHIDEventRef event, uint32_t field);

#define kIOHIDEventTypeTemperature 15
#define IOHIDEventFieldBase(type) (type << 16)

// AppleSMC structures
typedef struct {
    uint32_t key;
    struct {
        uint8_t major;
        uint8_t minor;
        uint8_t build;
        uint8_t reserved;
        uint16_t release;
    } vers;
    struct {
        uint16_t version;
        uint16_t length;
        uint32_t cpuPLimit;
        uint32_t gpuPLimit;
        uint32_t memPLimit;
    } pLimitData;
    struct {
        uint32_t size;
        uint32_t type;
        uint8_t attribute;
    } keyInfo;
    uint8_t result;
    uint8_t status;
    uint8_t data8;
    uint32_t data32;
    uint8_t bytes[32];
} SMCKeyData_t;

static uint32_t strToKey(const char *str) {
    return ((uint32_t)str[0] << 24) | ((uint32_t)str[1] << 16) | ((uint32_t)str[2] << 8) | (uint32_t)str[3];
}

static kern_return_t smcCall(io_connect_t conn, uint32_t selector, SMCKeyData_t *in, SMCKeyData_t *out) {
    size_t outSize = sizeof(SMCKeyData_t);
    return IOConnectCallStructMethod(conn, selector, in, sizeof(SMCKeyData_t), out, &outSize);
}

static int smcReadKey(io_connect_t conn, const char *keyStr, SMCKeyData_t *outVal) {
    SMCKeyData_t inData;
    SMCKeyData_t outData;
    memset(&inData, 0, sizeof(inData));
    memset(&outData, 0, sizeof(outData));

    inData.key = strToKey(keyStr);
    inData.data8 = 9; // kSMCGetKeyInfo
    if (smcCall(conn, 2, &inData, &outData) != kIOReturnSuccess || outData.result != 0) {
        return -1;
    }

    uint32_t dataSize = outData.keyInfo.size;
    uint32_t dataType = outData.keyInfo.type;

    memset(&inData, 0, sizeof(inData));
    inData.key = strToKey(keyStr);
    inData.keyInfo.size = dataSize;
    inData.data8 = 5; // kSMCReadKey
    if (smcCall(conn, 2, &inData, &outData) != kIOReturnSuccess || outData.result != 0) {
        return -1;
    }
    outData.keyInfo.size = dataSize;
    outData.keyInfo.type = dataType;
    *outVal = outData;
    return 0;
}

static double decodeSMCValue(const SMCKeyData_t *val) {
    uint32_t t = val->keyInfo.type;
    if (t == strToKey("flt ")) {
        float f = 0.0f;
        memcpy(&f, val->bytes, sizeof(float));
        return (double)f;
    } else if (t == strToKey("fpe2")) {
        uint16_t raw = ((uint16_t)val->bytes[0] << 8) | val->bytes[1];
        return (double)raw / 4.0;
    } else if (t == strToKey("sp78")) {
        int16_t raw = ((int16_t)val->bytes[0] << 8) | val->bytes[1];
        return (double)raw / 256.0;
    } else if (t == strToKey("ui8 ")) {
        return (double)val->bytes[0];
    } else if (t == strToKey("ui16")) {
        return (double)(((uint16_t)val->bytes[0] << 8) | val->bytes[1]);
    }
    return 0.0;
}

static void readTemperatures(double *cpuTempOut, double *gpuTempOut) {
    double cpuSum = 0.0;
    int cpuCount = 0;
    double gpuSum = 0.0;
    int gpuCount = 0;
    double maxDie = 0.0;

    IOHIDEventSystemClientRef client = IOHIDEventSystemClientCreate(kCFAllocatorDefault);
    if (!client) {
        *cpuTempOut = 0.0;
        *gpuTempOut = 0.0;
        return;
    }

    NSDictionary *match = @{@"PrimaryUsagePage": @(0xff00), @"PrimaryUsage": @(5)};
    IOHIDEventSystemClientSetMatching(client, (__bridge CFDictionaryRef)match);
    CFArrayRef services = IOHIDEventSystemClientCopyServices(client);

    if (services) {
        CFIndex count = CFArrayGetCount(services);
        for (CFIndex i = 0; i < count; i++) {
            IOHIDServiceClientRef service = (IOHIDServiceClientRef)CFArrayGetValueAtIndex(services, i);
            CFStringRef nameRef = (CFStringRef)IOHIDServiceClientCopyProperty(service, CFSTR("Product"));
            if (!nameRef) continue;
            NSString *name = (__bridge_transfer NSString *)nameRef;

            IOHIDEventRef event = IOHIDServiceClientCopyEvent(service, kIOHIDEventTypeTemperature, 0, 0);
            if (event) {
                double temp = IOHIDEventGetFloatValue(event, IOHIDEventFieldBase(kIOHIDEventTypeTemperature));
                CFRelease(event);
                if (temp > 5.0 && temp < 130.0) {
                    if ([name containsString:@"PMU tdie"] || [name containsString:@"SOC MTR"] || [name containsString:@"pACC"] || [name containsString:@"eACC"]) {
                        cpuSum += temp;
                        cpuCount++;
                    }
                    if ([name containsString:@"GPU"] || [name containsString:@"gpu"]) {
                        gpuSum += temp;
                        gpuCount++;
                    }
                    if (temp > maxDie) {
                        maxDie = temp;
                    }
                }
            }
        }
        CFRelease(services);
    }
    CFRelease(client);

    *cpuTempOut = cpuCount > 0 ? (cpuSum / cpuCount) : maxDie;
    *gpuTempOut = gpuCount > 0 ? (gpuSum / gpuCount) : *cpuTempOut;
}

static double readGPUBusy(void) {
    double busy = -1.0;
    CFMutableDictionaryRef matching = IOServiceMatching("AGXAccelerator");
    if (!matching) return busy;

    io_iterator_t iter = 0;
    if (IOServiceGetMatchingServices(kIOMainPortDefault, matching, &iter) == kIOReturnSuccess) {
        io_service_t service;
        while ((service = IOIteratorNext(iter)) != 0) {
            CFMutableDictionaryRef props = NULL;
            if (IORegistryEntryCreateCFProperties(service, &props, kCFAllocatorDefault, 0) == kIOReturnSuccess && props) {
                NSDictionary *dict = (__bridge NSDictionary *)props;
                NSDictionary *perf = dict[@"PerformanceStatistics"];
                if ([perf isKindOfClass:[NSDictionary class]]) {
                    NSNumber *util = perf[@"Device Utilization %"];
                    if (util) {
                        busy = [util doubleValue];
                    }
                }
                CFRelease(props);
            }
            IOObjectRelease(service);
        }
        IOObjectRelease(iter);
    }
    return busy;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        double cpuTemp = 0.0, gpuTemp = 0.0;
        readTemperatures(&cpuTemp, &gpuTemp);
        double gpuBusy = readGPUBusy();

        int fanCount = 0;
        NSMutableArray *fansJson = [NSMutableArray array];

        io_service_t smcService = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("AppleSMC"));
        if (smcService) {
            io_connect_t conn = 0;
            if (IOServiceOpen(smcService, mach_task_self(), 0, &conn) == kIOReturnSuccess) {
                SMCKeyData_t val;
                if (smcReadKey(conn, "FNum", &val) == 0) {
                    fanCount = (int)decodeSMCValue(&val);
                }
                for (int i = 0; i < fanCount && i < 4; i++) {
                    char keyAc[5], keyMx[5];
                    snprintf(keyAc, sizeof(keyAc), "F%dAc", i);
                    snprintf(keyMx, sizeof(keyMx), "F%dMx", i);
                    double rpm = 0.0, maxRpm = 0.0;
                    if (smcReadKey(conn, keyAc, &val) == 0) rpm = decodeSMCValue(&val);
                    if (smcReadKey(conn, keyMx, &val) == 0) maxRpm = decodeSMCValue(&val);
                    double pct = maxRpm > 0 ? (rpm / maxRpm) * 100.0 : 0.0;
                    [fansJson addObject:[NSString stringWithFormat:@"{\"index\":%d,\"rpm\":%.0f,\"max_rpm\":%.0f,\"pct\":%.1f}", i, rpm, maxRpm, pct]];
                }
                IOServiceClose(conn);
            }
            IOObjectRelease(smcService);
        }

        NSString *fansStr = [fansJson componentsJoinedByString:@","];
        printf("{\"cpu_temp\":%.1f,\"gpu_temp\":%.1f,\"gpu_busy\":%.1f,\"fan_count\":%d,\"fans\":[%s]}\n",
               cpuTemp, gpuTemp, gpuBusy, fanCount, [fansStr UTF8String]);
    }
    return 0;
}
