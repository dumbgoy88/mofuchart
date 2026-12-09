# Virtual Xbox 360 pad. Reads commands from a FIFO: "A 120", "B", "X","Y","START","UP","DOWN","LEFT","RIGHT","LB","RB","WAIT 500"
import sys,time,os
from evdev import UInput, AbsInfo, ecodes as e
caps={e.EV_KEY:[e.BTN_SOUTH,e.BTN_EAST,e.BTN_NORTH,e.BTN_WEST,e.BTN_TL,e.BTN_TR,e.BTN_SELECT,e.BTN_START,e.BTN_MODE,e.BTN_THUMBL,e.BTN_THUMBR],
 e.EV_ABS:[(e.ABS_X,AbsInfo(0,-32768,32767,16,128,0)),(e.ABS_Y,AbsInfo(0,-32768,32767,16,128,0)),(e.ABS_RX,AbsInfo(0,-32768,32767,16,128,0)),(e.ABS_RY,AbsInfo(0,-32768,32767,16,128,0)),
  (e.ABS_Z,AbsInfo(0,0,255,0,0,0)),(e.ABS_RZ,AbsInfo(0,0,255,0,0,0)),(e.ABS_HAT0X,AbsInfo(0,-1,1,0,0,0)),(e.ABS_HAT0Y,AbsInfo(0,-1,1,0,0,0))]}
ui=UInput(caps,name='Microsoft X-Box 360 pad',vendor=0x045e,product=0x028e,version=0x110,bustype=e.BUS_USB)
B={'A':e.BTN_SOUTH,'B':e.BTN_EAST,'X':e.BTN_WEST,'Y':e.BTN_NORTH,'LB':e.BTN_TL,'RB':e.BTN_TR,'BACK':e.BTN_SELECT,'START':e.BTN_START}
H={'SRIGHT':(e.ABS_X,32767),'SLEFT':(e.ABS_X,-32768),'SUP':(e.ABS_Y,-32768),'SDOWN':(e.ABS_Y,32767),'RSRIGHT':(e.ABS_RX,32767),'RSUP':(e.ABS_RY,-32768),'UP':(e.ABS_HAT0Y,-1),'DOWN':(e.ABS_HAT0Y,1),'LEFT':(e.ABS_HAT0X,-1),'RIGHT':(e.ABS_HAT0X,1)}
fifo=sys.argv[1]
if not os.path.exists(fifo): os.mkfifo(fifo)
print('ready',flush=True)
batches=0
while True:
    with open(fifo) as f:
        for line in f:
            for cmd in line.split(';'):
                p=cmd.split();
                if not p: continue
                k=p[0].upper(); ms=int(p[1]) if len(p)>1 else 120
                if k=='WAIT': time.sleep(ms/1000); continue
                if k=='QUIT': ui.close(); sys.exit()
                if k in B: ui.write(e.EV_KEY,B[k],1); ui.syn(); time.sleep(ms/1000); ui.write(e.EV_KEY,B[k],0); ui.syn()
                elif k in H: a,v=H[k]; ui.write(e.EV_ABS,a,v); ui.syn(); time.sleep(ms/1000); ui.write(e.EV_ABS,a,0); ui.syn()
                time.sleep(0.3)
    batches+=1
    with open(fifo+'.done','w') as d: d.write(str(batches))
