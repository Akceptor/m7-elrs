#pragma once
#include <stdint.h>
#include <stddef.h>

// Datagram-local parsing: partial frames never carry into a different sender's packet.
namespace m7 {
inline uint8_t crc(const uint8_t *p, size_t size)
{
    uint8_t c = 0;
    while (size--) {
        c ^= *p++;
        for (unsigned i = 0; i < 8; ++i) c = (c & 128) ? (c << 1) ^ 0xd5 : c << 1;
    }
    return c;
}
class Input {
    volatile uint32_t lastRc = 0;
    volatile bool receivedRc = false;
public:
    void expire(uint32_t now) { if (!active(now)) receivedRc = false; }
    bool active(uint32_t now) const { return receivedRc && uint32_t(now - lastRc) < 500000u; }
    template<class Handler>
    unsigned datagram(const uint8_t *data, size_t size, uint32_t now, Handler handler)
    {
        unsigned accepted = 0;
        while (size >= 4) {
            if (data[0] != 0xee && data[0] != 0xc8) { ++data; --size; continue; }
            const size_t length = size_t(data[1]) + 2;
            if (length < 4 || length > 64) { ++data; --size; continue; }
            if (length > size) break;
            const uint8_t type = data[2];
            // Protect the normal CRSF handler's fixed RC payload and extended payload reads.
            bool valid = type == 0x16 ? length == 26 : type >= 0x28 && length >= 8;
            if (type == 0x28) valid = length >= 6; // device ping has addresses only
            if (type == 0x32) valid = length >= 9; // command + subcommand + model id
            if (valid && crc(data + 2, length - 3) == data[length - 1]) {
                if (type == 0x16) { lastRc = now; receivedRc = true; }
                handler(data, length);
                ++accepted;
            }
            data += length;
            size -= length;
        }
        return accepted;
    }
};
}
