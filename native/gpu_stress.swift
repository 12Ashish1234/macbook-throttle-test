import Foundation
import Metal

var shouldStop = false
signal(SIGTERM) { _ in shouldStop = true }
signal(SIGINT) { _ in shouldStop = true }

guard let device = MTLCreateSystemDefaultDevice() else {
    fputs("No Metal device found\n", stderr)
    exit(1)
}

let shaderSource = """
#include <metal_stdlib>
using namespace metal;

kernel void burn(device float *out [[buffer(0)]], uint id [[thread_position_in_grid]]) {
    float x = float(id % 1024) * 0.001f + 1.1f;
    float y = 1.0001f;
    for (int i = 0; i < 4096; i++) {
        x = fma(x, y, 0.00013f);
        x = sin(x) + cos(x * 0.5f) + 1.25f;
    }
    out[id] = x;
}
"""

guard let library = try? device.makeLibrary(source: shaderSource, options: nil),
      let function = library.makeFunction(name: "burn"),
      let pipeline = try? device.makeComputePipelineState(function: function),
      let queue = device.makeCommandQueue() else {
    fputs("Failed to initialize Metal pipeline\n", stderr)
    exit(1)
}

let elementCount = 1024 * 256
guard let buffer = device.makeBuffer(length: elementCount * MemoryLayout<Float>.size, options: .storageModePrivate) else {
    fputs("Failed to allocate Metal buffer\n", stderr)
    exit(1)
}

let threadgroupWidth = min(pipeline.maxTotalThreadsPerThreadgroup, 256)
let threadsPerGrid = MTLSize(width: elementCount, height: 1, depth: 1)
let threadsPerGroup = MTLSize(width: threadgroupWidth, height: 1, depth: 1)

while !shouldStop {
    autoreleasepool {
        guard let cmd = queue.makeCommandBuffer(),
              let enc = cmd.makeComputeCommandEncoder() else { return }
        enc.setComputePipelineState(pipeline)
        enc.setBuffer(buffer, offset: 0, index: 0)
        enc.dispatchThreads(threadsPerGrid, threadsPerThreadgroup: threadsPerGroup)
        enc.endEncoding()
        cmd.commit()
        cmd.waitUntilCompleted()
    }
}
