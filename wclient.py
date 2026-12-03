from wumppkt import *
from socket import *
import sys
import time

def main():
    srcport = 0
    destport = SERVERPORT
    filename = 'vanilla'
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

    req_send_time = time.monotonic()
    max_req_retries = 20
    req_retries = 0

    while True:
        try:
            (buf, src) = s.recvfrom(1024)
            if src[0] == dest and len(buf) >= EHEADERSIZE:
                if protocol(buf) == THEPROTO and opcode(buf) == ERRORop:
                    (err_code,) = struct.unpack_from('>H', buf, BASESIZE)
                    match err_code:
                        case 1:
                            print("EBADPORT Error: packet from wrong port", file=sys.stderr)
                        case 2:
                            print("EBADPROTO Error: unknown protocol", file=sys.stderr)
                        case 3:
                            print("EBADOPCODE Error: unknown opcode", file=sys.stderr)
                        case 4:
                            print("ENOFILE Error: REQ for nonexistent file", file=sys.stderr)
                        case 5:
                            print("ENOPERM Error: REQ for file with wrong permissions", file=sys.stderr)
                    return
                elif protocol(buf) == THEPROTO and opcode(buf) == HANDOFFop:
                    if len(buf) == 4:
                        break
                    else:
                        print(f"Warning: Handoff is incorrect length: {len(buf)}", file=sys.stderr)
                        continue
        except TimeoutError:
            if req_retries == max_req_retries:
                print('Error: Exceeded max retires resending req', file=sys.stderr)
                return
            if time.monotonic() - req_send_time >= INITTIMEOUT:
                print("Warning: Too much time has passed waiting for handoff, resending req", file=sys.stderr)
                s.sendto(reqbody, (dest, destport))
                req_send_time = time.monotonic()
                req_retries += 1
            else:
                continue
    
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
    mismatch_hosts = []
    mismatch_ports = []
    dally_end = None

    out_of_order_blocks = {}
    
    while True:
        if dally_end:
            if dally_end - time.monotonic() <= 0:
                return
            else:
                s.settimeout(dally_end - time.monotonic())
        try:
            (buf, src) = s.recvfrom(1024)
            
            # Check to make sure the host and port match
            if src[0] != dest:
                if src[0] not in mismatch_hosts:
                    mismatch_hosts.append(src[0])
                    print(f"Warning: {src[0]} does not match dest: {dest}", file=sys.stderr)
                continue
            else:
                mismatch_hosts = []
            if src[1] != newport:
                if src[1] not in mismatch_ports:
                    mismatch_ports.append(src[1])
                    if req_retries > 0:
                        print(f"Warning: {src[1]} does not match new port: {newport}. Most likely there are multiple server instances on multiple ports", file=sys.stderr)
                    else:
                        print(f"Warning: {src[1]} does not match new port: {newport}", file=sys.stderr)
                err_pkt = struct.pack('>BBH', THEPROTO, ERRORop, EBADPORT)
                s.sendto(err_pkt, src)
                continue
            else:
                mismatch_ports = []
        except TimeoutError:
            if dally_end and time.monotonic() >= dally_end:
                return
            if time.monotonic() - send_time >= INITTIMEOUT:
                s.sendto(last_ack.write(), (dest, newport))
                send_time = time.monotonic()
                print("Warning: Too much time has passed since last packet, resending last ack", file=sys.stderr)
            continue
        except Exception as err:
           print(f"Error: {err}", file=sys.stderr)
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
                (err_code,) = struct.unpack_from('>H', buf, BASESIZE)
                print(f"opcode ({opcode(buf)}) does not equal DATAop ({DATAop}). Error code {err_code}", file=sys.stderr)
                return
            print(f"Warning: Unexpected opcode: {opcode(buf)}", file=sys.stderr)
            continue

        data = DATA.read(buf)
           
        printinfo(buf, src)
       
        #print(data)
        # print('blocknum: ', data.blocknum())
        block = data.blocknum()
        print('received block', block, file=sys.stderr)
        if expected_block == block:
            sys.stdout.buffer.write(data.databuf)
            if len(data.databuf) < MAXDATASIZE: 
                if dally_end is None:
                    dally_end = time.monotonic() + 2 * INITTIMEOUT
                    print("Starting DALLY", file=sys.stderr)
            expected_block += 1
            while expected_block in out_of_order_blocks:
                buffered_data = out_of_order_blocks.pop(expected_block)
                sys.stdout.buffer.write(buffered_data)
                if len(buffered_data) < MAXDATASIZE:
                    if dally_end is None:
                        dally_end = time.monotonic() + 2 * INITTIMEOUT
                        print("Starting DALLY", file=sys.stderr)
                expected_block += 1
            ack = ACK(expected_block - 1)
            last_ack = ack
            s.sendto(ack.write(), (dest, newport))
            send_time = time.monotonic()
        elif expected_block < block < expected_block + winsize:
            out_of_order_blocks[block] = data.databuf
        else:
            if block == expected_block - 1:
                print("Warning: Duplicate block, sending last ack", file=sys.stderr)
                s.sendto(last_ack.write(), (dest, newport))
                send_time = time.monotonic()
            elif time.monotonic() - send_time >= INITTIMEOUT:
                s.sendto(last_ack.write(), (dest, newport))
                print("Warning: Too much time has passed since last good packet, resending last ack", file=sys.stderr)
                send_time = time.monotonic()
            else:
                print(f"Warning: block {block} does not match expected block {expected_block}, ignoring", file=sys.stderr)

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
