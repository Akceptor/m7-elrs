#include "M7Input.h"
#include <cassert>
#include <vector>
#include <cstdio>
using namespace m7;
static std::vector<uint8_t> frame(uint8_t type, size_t payload) {
 std::vector<uint8_t> f(payload + 4, 0); f[0]=0xee; f[1]=payload+2; f[2]=type;
 f.back()=crc(f.data()+2,f.size()-3); return f;
}
int main() {
 auto rc=frame(0x16,22); unsigned count=0; Input input;
 assert(!input.active(0));
 assert(input.datagram(rc.data(),rc.size(),100,[&](const uint8_t*,size_t){++count;})==1);
 assert(count==1 && input.active(100) && input.active(500099) && !input.active(500100));
 auto bad=rc; bad.back()^=1;
 assert(input.datagram(bad.data(),bad.size(),500000,[&](const uint8_t*,size_t){++count;})==0);
 assert(!input.active(500100));
 auto ping=frame(0x28,2);
 assert(input.datagram(ping.data(),ping.size(),600000,[&](const uint8_t*,size_t){++count;})==1);
 assert(!input.active(600000));
 auto command=frame(0x32,4); // model select needs 3 payload bytes after extended addresses
 assert(input.datagram(command.data(),command.size(),0,[](const uint8_t*,size_t){})==0);
 auto shortRc=frame(0x16,21);
 assert(input.datagram(shortRc.data(),shortRc.size(),0,[](const uint8_t*,size_t){})==0);
 assert(input.datagram(rc.data(),rc.size()-1,0,[](const uint8_t*,size_t){})==0);
 uint8_t huge[]={0xee,255,0x16};
 assert(input.datagram(huge,sizeof(huge),0,[](const uint8_t*,size_t){})==0);
 std::vector<uint8_t> both=rc; both.insert(both.end(),ping.begin(),ping.end());
 assert(input.datagram(both.data(),both.size(),0xfffffff0u,[](const uint8_t*,size_t){})==2);
 assert(input.active(0x20) && !input.active(0x7a110u));
 assert(input.datagram(rc.data(),rc.size(),0,[](const uint8_t*,size_t){})==1 && input.active(0));
 input.expire(500000);
 assert(!input.active(0)); // a full timer cycle cannot revive expired input
 puts("ELRS UDP parser and RC timeout tests passed");
}
