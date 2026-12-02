from wumppkt import *
from socket import *
import sys
import time

def main():
    srcport = 0
    destport = SERVERPORT
    filename = 'nofile'
    desthost = 'ulam.cs.luc.edu'
    winsize  = 1
    latchport = 0
    expected_block = 1
    
    args = sys.argv

    send_time = time.monotonic()
    
    if len(args) > 1: filename = args[1]
    if len(args) > 2: winsize = int(args[2])
    if len(args) > 3: desthost = args[3]
    if len(args) > 4: print('usage: wclient.py filename [winsize [hostname]]')
    
    print('Looking up address of {}... '.format(desthost), file=sys.stderr, end='')
    try:
        dest = gethostbyname(desthost)
    except (gaierror, herror) as mesg:     # GAIerror: error in gethostbyname()
        errno,errstr=mesg.args
        print("\n   ", errstr, file=sys.stderr);
        return;
    print("got it: " + dest, file=sys.stderr)
    addr=(dest, destport)                  # a socket address
    s = socket(AF_INET, SOCK_DGRAM)
    s.settimeout(INITTIMEOUT)             
    
    # build REQ and send it
    
    req = REQ(winsize, filename)
    reqbody = req.write()
    # print('reqbody:', reqbody, file=sys.stderr)
    s.sendto(reqbody, (dest, destport))
    
    ##########################################################
    # wait for handoff, send ACK[0]
    
    try:
        (buf, src) = s.recvfrom(1024)
        if src[0] == dest and len(buf) >= EHEADERSIZE:
            if protocol(buf) == THEPROTO and opcode(buf) == ERRORop:
                (err_code,) = struct.unpack_from('>H', buf, BASESIZE)
                match err_code:
                    case 1:
                        print("Error code 1: packet from wrong port", file=sys.stderr)
                    case 2:
                        print("Error code 2: unknown protocol", file=sys.stderr)
                    case 3:
                        print("Error code 3: unknown opcode", file=sys.stderr)
                    case 4:
                        print("Error code 4: REQ for nonexistent file", file=sys.stderr)
                    case 5:
                        print("Error code 5: REQ for file with wrong permissions", file=sys.stderr)
                return
    except TimeoutError:
        print('hard timeout waiting for HANDOFF', file=sys.stderr)
        return
    
    # print('length of buf received: ', len(buf), file=sys.stderr)
    # print(buf, file=sys.stderr)
    h = HANDOFF()
    h = h.read(buf)
    newport = h.newport()
    print('HANDOFF received; new port is', newport, file=sys.stderr)
    
    # send ACK[0] to newport
    ack = ACK(0)
    ackbody = ack.write()
    s.sendto(ackbody, (dest, newport))
    send_time = time.monotonic()
    
    ##########################################################
    # main loop: wait for each DATA[N] and send ACK[N] in response
    # all DATA[N] must come from newport

    last_ack = ACK(0)
    
    while True:
        try:
            (buf, src) = s.recvfrom(1024)
            
            # Check to make sure the host and port match
            if src[0] != dest:
                print(f"{src[0]} does not match dest: {dest}", file=sys.stderr)
                continue
            if src[1] != newport:
                print(f"{src[1]} does not match new port: {newport}", file=sys.stderr)
                err_pkt = struct.pack('>BBH', THEPROTO, ERRORop, EBADPORT)
                s.sendto(err_pkt, src)
                continue
        except TimeoutError:
            if time.monotonic() - send_time >= INITTIMEOUT:
                s.sendto(last_ack.write(), (dest, newport))
                send_time = time.monotonic()
                print("Error: too much time has passed since last packet, resending last ack", file=sys.stderr)
            continue
        #    print('timeout', file=sys.stderr)
        #    return
        except:
           return

        # proto = protocol(buf)
        # OPcode = opcode(buf)
        srcport = src[1]

        # Check the packet size
        if len(buf) < DHEADERSIZE or len(buf) > DHEADERSIZE + MAXDATASIZE:
            print(f"Wrong packet length: {len(buf)}", file=sys.stderr)
            continue
       
        if protocol(buf) != THEPROTO:
            print(f"protocol(buf) ({protocol(buf)}) does not equal THEPROTO ({THEPROTO})", file=sys.stderr)
            continue
        if opcode(buf) != DATAop:
            if len(buf) >= EHEADERSIZE and opcode(buf) == ERRORop:
                print("error here", file=sys.stderr)

            # print(f"opcode(buf) ({opcode(buf)}) does not equal DATAop ({DATAop})", file=sys.stderr)
            continue

        data = DATA.read(buf)
           
        printinfo(buf, src)
       
        #print(data)
        # print('blocknum: ', data.blocknum())
        block = data.blocknum()
        print('received block', block, file=sys.stderr)
        is_last_block = False
        if expected_block == block:
            expected_block += 1
            sys.stdout.buffer.write(data.databuf)
            if len(data.databuf) < MAXDATASIZE: 
                is_last_block = True
            ack = ACK(expected_block - 1)
            last_ack = ack
            s.sendto(ack.write(), (dest, newport))
            send_time = time.monotonic()
        else:
            if time.monotonic() - send_time >= INITTIMEOUT:
                s.sendto(last_ack.write(), (dest, newport))
                print("Error: too much time has passed since last good packet, resending last ack", file=sys.stderr)
                send_time = time.monotonic()
        if is_last_block: return

#################################################################       
# prints packet type, length, protocol, source, etc
# pktbuf is the entire packet body, including the HUMP header

def printinfo(pktbuf, pktsrc):
    pkt_proto = protocol(pktbuf)
    pkt_opcode = opcode(pktbuf)
    length = len(pktbuf)
    print('received packet: length={}, proto={}, opcode={}, source=({},{}), time={}'.format(
    	length, pkt_proto, pkt_opcode, pktsrc[0], pktsrc[1], time.time_ns() // 1000000), file=sys.stderr)
    if pkt_opcode == DATAop:
        data = DATA.read(pktbuf)		# python static method from class DATA
        print('    DATA packet, block={}'.format(data.blocknum()), file=sys.stderr)
    

main()
