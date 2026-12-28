// Narrow C ABI for the in-process, streaming preview transform.
// All sample buffers are planar float32 arrays owned by the Python caller.
#include <memory>
#include "signalsmith-stretch.h"

using Stretcher = signalsmith::stretch::SignalsmithStretch<float>;
struct Preview {
    Stretcher effect{0};
    int lead = 0;
};

#define API extern "C" __declspec(dllexport)

API Preview *preview_create(int channels, int rate, int frames, double speed, double semitones, int *lead) noexcept {
    if (channels < 1 || channels > 2 || rate < 8000 || rate > 384000 ||
        frames < 1 || !(speed >= .5 && speed <= 2.) || !(semitones >= -12 && semitones <= 12))
        return nullptr;
    try {
        auto self = std::make_unique<Preview>();
        // Limit the analysis support for short one-shots. The normal preset
        // would otherwise span the entire slice and most of its zero padding.
        int block = std::clamp(frames, std::max(rate/100, 256), 12*rate/100);
        self->effect.configure(channels, block, block/4);
        self->effect.setTransposeSemitones(static_cast<float>(semitones));
        self->lead = self->effect.outputSeekLength(static_cast<float>(speed));
        *lead = self->lead;
        return self.release();
    } catch (...) { return nullptr; }
}

API int preview_prime(Preview *self, const float *input, int samples) noexcept {
    if (!self || samples != self->lead) return 0;
    try {
        const float *channels[2] = {input, input + samples};
        self->effect.outputSeek(channels, samples);
        return 1;
    } catch (...) { return 0; }
}

API int preview_process(Preview *self, const float *input, int inFrames, float *output, int outFrames) noexcept {
    if (!self || inFrames < 0 || outFrames <= 0) return 0;
    try {
        const float *src[2] = {input, input + inFrames};
        float *dst[2] = {output, output + outFrames};
        self->effect.process(src, inFrames, dst, outFrames);
        return 1;
    } catch (...) { return 0; }
}

API void preview_free(Preview *self) noexcept { delete self; }
