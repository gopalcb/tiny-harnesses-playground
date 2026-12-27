import { arrangement } from "./afterglow-score.js";

const rad = Math.PI/180;
export const sections = arrangement.phrases;
export const danceBeats = sections.length * arrangement.beatsPerPhrase;
export const danceDuration = mix => danceBeats * 60000 / (mix?.bpm ?? arrangement.bpm);
const clamp = (v,lo=0,hi=1) => Math.min(hi,Math.max(lo,v));
const mix = (a,b,t) => a+(b-a)*t;
const ease = t => (t=clamp(t), t*t*(3-2*t));
const sin = a => Math.sin(a*rad), cos = a => Math.cos(a*rad);
const polar = (p,length,angle) => [p[0]+length*sin(angle),p[1]-length*cos(angle)];
// Beat, hips (x, height), spine lean, turn, ankle positions, arm angles, head tilt.
// Positive heights go up from the stage. Arm angles start at six o'clock.
const keys = [];
function key(b,x,y,lean,yaw,lx,ly,rx,ry,lu,lf,ru,rf,tilt=0) {
  keys.push([b,x,y,lean,yaw,lx,ly,rx,ry,lu,lf,ru,rf,tilt]);
}
// Hit a diagonal, pull the elbows in, then alternate step-touches.
key(0, -14,112,-9,-12,-56,0,52,0,-60,38,127,135,-9);
key(.38,-10,122,-3,0,-56,0,52,0,-78,-99,100,105,6);
key(.75,-5,96,6,10,-56,0,52,0,-57,66,65,-70,12);
for (let i=0;i<2;i++) {
  const b=1+4*i;
  key(b, 18,111,12,23,-56,0,52,0,-35,70,95,154,3);
  key(b+.45,44,127,-5,30,10,27,52,0,15,103,78,98,-15);
  key(b+.8,44,112,-10,8,29,0,52,0,-55,36,52,171,-7);
  key(b+1,37,114,-12,-8,29,0,52,0,-89,-102,35,-55,-11);
  key(b+1.47,14,128,-5,-18,-22,36,52,0,-110,-131,58,-45,4);
  key(b+1.8,-4,96,6,-3,-56,0,52,0,-62,68,65,-71,9);
  key(b+2,-26,111,-12,-26,-56,0,52,0,-96,-154,29,-72,-5);
  key(b+2.45,-47,126,7,-23,-56,0,-16,28,-76,-95,-14,-102,14);
  key(b+2.8,-44,110,9,-6,-56,0,-30,0,-51,-168,52,-36,6);
  if(i) break;
  key(b+3,-36,114,12,8,-56,0,-30,0,-35,55,91,99,11);
  key(b+3.5,-12,124,0,21,-56,0,24,34,-54,42,115,130,-2);
  key(b+3.83,0,99,-4,8,-56,0,52,0,-62,68,65,-71,-8);
}
// Shuffle. The support foot slides back as the opposite knee rises.
key(8,-40,113,12,55,-56,0,-30,0,-45,-4,42,132,7);
for(let i=0;i<8;i++) {
  const b=8+i, x=-40+i*10, swap=i%2;
  function run(dt,dx,y,lean,ax,ay,bx,by,upper,lower,back,fore,nod){
    const legs=swap?[bx,by,ax,ay]:[ax,ay,bx,by];
    const arms=swap?[upper,lower,back,fore]:[back,fore,upper,lower];
    key(b+dt,x+dx,y,lean,76,...legs,...arms,nod);
  }
  const high = i===3 || i===7;
  run(.35,4,135,7,x+34,high?84:60,x+2,0,high?79:54,high?155:134,-61,4,-12);
  run(.63,6,123,11,x+61,0,x-47,0,46,112,-54,-12,-5);
  run(.83,8,102,18,x+48,0,x-55,0,31,101,-42,4,8);
  run(1,10,117,14,x+30,0,x-29,27,5,85,-15,50,2);
}
// A wave passes through wrists, elbows, chest and shoulders in both directions.
key(16.5,24,122,1,20,-16,14,59,0,-78,-78,76,75,-8);
key(17,0,111,-8,-15,-61,0,59,0,-90,-90,90,90,-4);
key(17.35,-13,114,-9,-25,-61,0,59,0,-78,-147,90,90,9);
key(17.75,-23,118,-5,-20,-61,0,59,0,-129,-52,90,90,13);
key(18.12,-10,103,6,0,-61,0,59,0,-91,-80,91,91,-8);
key(18.49,10,112,12,12,-61,0,59,0,-90,-90,123,47,-14);
key(18.88,27,119,5,26,-61,0,59,0,-90,-90,73,143,-5);
key(19.18,28,113,0,26,-61,0,59,0,-90,-90,90,92,8);
key(19.54,20,110,0,14,-61,0,59,0,-90,-90,92,180,-6);
key(20,2,99,-4,0,-61,0,59,0,-88,-180,90,178,12);
key(20.43,-10,119,-6,-8,-61,0,59,0,-154,-89,32,89,-11);
key(20.9,0,104,0,0,-61,0,59,0,-91,-180,90,180,7);
key(21.35,16,118,8,16,-61,0,59,0,-39,-86,148,89,-13);
key(21.82,6,93,4,0,-61,0,59,0,-70,52,69,-54,9);
key(22,0,106,-4,0,-61,0,59,0,-90,-11,90,11,-9);
key(22.46,10,122,0,10,-61,0,59,0,-133,-141,133,141,-7);
key(22.83,27,101,12,25,-61,0,59,0,-54,48,55,-38,9);
key(23.3,62,128,14,55,47,36,59,0,11,118,-45,26,-12);
key(23.72,95,107,-8,75,79,0,121,0,-35,54,67,145,8);
// Moonwalk. Alternate a raised heel over a fixed toe with a flat sliding foot.
key(24,111,122,-12,86,79,0,121,0,-34,32,78,158,-14);
for(let i=0;i<4;i++) {
  const b=24+i*2, x=110-i*55;
  function glide(dt,y,lean,front,back,h,arm,fore,other,wrist,tilt){
    const legs=i%2?[front,0,back,h]:[back,h,front,0];
    key(b+dt,x-27.5*dt,y,lean,85,...legs,arm,fore,other,wrist,tilt);
  }
  glide(.28,129,-13,x+11,x-31,15,-46,-14,75,157,-10);
  glide(1.06,122,-9,x-20,x-31,16,-20,37,66,163,5);
  glide(1.77,126,-15,x-86,x-31,16,-53,-21,82,151,-13);
  glide(2,119,-7,x-86,x-31,0,-31,22,69,159,3);
}
// Skating hops, low sweeps and high kicks.
key(32.4,-111,97,11,48,-141,0,-86,0,-46,54,48,-36,9);
key(32.85,-102,132,-10,33,-119,0,-45,76,-57,-92,54,153,-10);
key(33.2,-105,129,-18,22,-119,0,20,120,-103,-120,18,68,-15);
key(33.53,-97,116,-6,14,-119,0,-49,58,-72,-77,61,129,4);
key(34,-58,96,15,9,-119,0,3,0,-29,57,89,146,11);
key(34.43,2,139,9,-12,-62,52,12,8,-48,38,115,118,-13);
key(34.83,28,114,18,-25,-27,74,17,0,-60,-150,78,76,4);
key(35.18,42,130,18,-28,-85,135,28,0,-26,-54,104,123,-12);
key(35.6,48,116,3,0,6,51,28,0,-78,-113,75,61,5);
key(36,28,87,-9,-9,-31,0,87,0,-61,58,58,-47,14);
key(36.32,6,121,-16,-21,-31,0,87,0,-100,-122,66,96,-7);
key(36.79,-16,178,-9,0,-132,123,100,130,-135,-140,135,140,-10);
key(37.12,-43,136,-6,12,-101,20,32,37,-99,-90,97,96,-2);
key(37.39,-64,81,21,18,-105,0,-3,0,-33,68,49,-33,13);
key(37.86,-89,113,1,-17,-105,0,-49,23,-94,-137,42,96,-8);
key(38.28,-106,125,-14,-25,-105,0,-83,0,-139,-146,54,-39,-6);
key(38.7,-119,96,-9,0,-154,0,-83,0,-62,44,69,-32,11);
key(39,-124,111,-16,-8,-154,0,-83,0,-103,-111,82,124,-12);
key(39.54,-131,123,-4,0,-154,0,-83,0,-152,-163,148,165,-7);
// Cartwheel. The trailing leg kicks through first. Arms lock to fixed floor
// contacts in skeleton() while the pelvis travels over the shoulders.
key(40,-119,89,26,7,-154,0,-83,0,-135,-148,151,132,11);
key(40.42,-101,100,56,5,-160,19,-83,0,-83,-91,75,66,3);
key(40.84,-84,106,92,0,-211,93,-83,0,24,40,-10,-7,-8);
key(41.25,-60,144,135,0,-178,202,-95,16,26,24,-10,-7,-4);
key(41.66,-29,171,162,0,-3,300,-137,101,19,15,-12,-10,0);
key(42,0,179,180,0,88,280,-88,280,15,15,-15,-15,0);
key(42.34,29,171,198,0,137,101,3,300,12,10,-19,-15,0);
key(42.75,60,144,225,0,95,16,178,202,10,7,-26,-24,4);
key(43.16,84,106,268,0,83,0,211,93,10,7,-24,-40,8);
key(43.58,101,100,304,0,83,0,160,19,-75,-66,83,91,-3);
key(44,119,89,334,0,83,0,154,0,-151,-132,135,148,-11);
// Land, drop into a deep side lunge and roll back up through the spine.
key(44.48,112,121,356,0,83,0,154,0,-150,-164,151,161,-4);
key(45,90,97,338,-24,25,0,154,0,-89,-66,76,101,11);
key(45.55,54,63,319,-20,25,0,166,0,-24,14,96,127,5);
key(46,44,50,318,-13,25,0,166,0,-22,12,122,147,-13);
key(46.39,42,56,327,-10,25,0,166,0,-18,16,117,151,-6);
key(46.87,45,88,348,0,25,0,142,0,-42,66,65,55,16);
key(47.38,43,125,367,10,25,0,74,26,-66,-121,82,152,-15);
key(47.75,37,107,368,24,25,0,67,0,-46,55,60,-48,8);

for(let i=0;i<2;i++){
  const b=48+i*4, s=i?-1:1;
  function hit(t,x,y,a,j,l,h,r,k,u,v,w,z,n) {
    key(b+t,s*x,y,s*a,s*j,...(s>0?[l,h,r,k,u,v,w,z]:[-r,k,-l,h,-w,-z,-u,-v]),s*n);
  }
  hit(0,31,112,-8,6,10,10,67,0,-55,45,76,106,3);
  hit(.49,15,120,-12,-8,-44,0,67,0,-46,44,132,132,-10);
  hit(.84,-5,97,10,-20,-53,0,67,0,-35,52,16,-36,13);
  hit(1.28,-11,119,-8,7,-53,0,67,0,-47,39,134,137,-11);
  hit(1.75,-29,103,12,12,-53,0,67,0,-39,52,4,-49,12);
  hit(2.14,-43,127,6,26,-53,0,12,62,-23,83,77,151,-9);
  hit(2.5,-51,114,-6,9,-53,0,-22,16,-72,4,72,20,6);
  hit(2.91,-50,128,-13,-6,-53,0,7,82,-97,-136,80,132,-7);
  hit(3.33,-45,111,-2,0,-53,0,-7,0,-81,-32,65,-21,8);
  hit(3.73,-37,122,8,-4,-67,0,-13,12,-80,-95,60,-40,-9);
}
// Wind up, spin, jump, recoil and stick the final diagonal.
key(56,31,101,-10,-29,12,0,67,0,-96,-107,15,-59,8);
key(56.45,18,123,-4,-53,12,0,49,43,-103,-122,-20,-91,-13);
key(56.93,9,128,3,35,12,0,47,56,-59,55,73,93,4);
key(57.41,6,130,1,160,12,0,-20,54,-49,67,45,-65,-8);
key(57.84,1,126,-4,294,12,0,40,31,-76,-89,83,93,-7);
key(58.25,8,111,7,360,-48,0,64,0,-105,-126,99,117,5);
key(58.75,7,78,19,365,-48,0,64,0,-32,56,41,-36,13);
key(59.13,0,125,1,360,-48,0,48,0,-104,-122,104,122,-7);
key(59.6,-6,195,-8,348,-113,122,80,118,-146,-166,119,132,-11);
key(59.97,-9,158,-4,355,-68,55,51,53,-103,-99,106,112,6);
key(60.25,-12,85,15,367,-66,0,46,0,-38,64,48,-60,15);
key(60.63,-24,110,3,353,-66,0,46,0,-82,-72,76,62,-8);
key(61,-33,120,-12,335,-66,0,46,0,-114,-118,43,-49,-8);
key(61.45,-18,94,9,351,-66,0,46,0,-45,55,53,-58,13);
key(61.87,8,111,-6,371,-66,0,46,0,-50,43,120,129,-6);
key(62.18,17,105,-13,382,-66,0,46,0,-46,64,132,131,-7);
key(62.5,13,108,-10,380,-66,0,46,0,-44,60,129,132,-6);
key(63,13,108,-10,380,-66,0,46,0,-44,60,129,132,-6);
key(64,13,109,-10,380,-66,0,46,0,-44,60,129,132,-7);

// Two extra phrases for live arrangements. The preview still ends at beat 64.
// Charleston: sweep the free foot back, then flick it past the planted heel.
for (let i=0;i<4;i++) {
  const side=i%2?-1:1;
  function flick(dt,x,y,lean,foot,lift,lu,lf,ru,rf,nod) {
    const legs=side>0?[-26,0,foot,lift]:[-foot,lift,26,0];
    const arms=side>0?[lu,lf,ru,rf]:[-ru,-rf,-lu,-lf];
    key(64+i*2+dt,side*x,y,side*lean,360+side*38,...legs,...arms,nod);
  }
  if (i) flick(0,0,112,3,26,0,-43,12,44,-11,6);
  flick(.32,-21,123,19,-92,51,-65,-83,62,124,-10);
  flick(.66,-25,106,9,-37,21,-45,13,34,84,6);
  flick(1,-21,128,-5,14,73,8,106,7,-37,-7);
  flick(1.32,-18,125,-16,98,i%2?87:65,41,103,-47,-69,-8);
  flick(1.65,-23,106,5,16,31,-33,56,37,-31,10);
}
// Cross jacks: spring from a narrow crossover into a wide landing. Alternate
// the leading ankle and hit a different diagonal on every other jump.
for (let i=0;i<4;i++) {
  const b=72+2*i, s=i%2?-1:1;
  key(b,0,103,0,0,-26,0,26,0,-34,54,34,-54,8);
  key(b+.32,0,150,0,0,-62,36,62,36,-106,-122,106,122,-7);
  key(b+.58,0,115,0,0,-70,0,70,0,-149,-156,149,156,-5);
  key(b+.95,16*s,93,12*s,13*s,-70,0,70,0,-88+34*s,-101+39*s,88+34*s,101+39*s,3);
  key(b+1.35,0,151,-5*s,0,-18,26,18,26,-43,49,43,-49,-7);
  key(b+1.64,0,114,0,21*s,12,0,-12,0,-34,93,34,-93,6);
}
key(80,0,103,0,0,-26,0,26,0,-34,54,34,-54,8);

// Shape-preserving Hermite interpolation keeps planted feet perfectly still
// and carries speed through the middle of a swing without overshooting a hit.
for (const k of keys) {
  if (k[0]>=48) k[3]+=360;
  if (k[0]>=72) k[4]+=360;
}
const slopes = keys.map((k,i) => k.map((v,j) => {
  const p=keys[i-1], q=keys[i+1];
  if (!p || !q || k[0]===64) return 0;
  const a=(v-p[j])/(k[0]-p[0]), b=(q[j]-v)/(q[0]-k[0]);
  return a*b>0 ? 2*a*b/(a+b) : 0;
}));
function sample(b) {
  let i=0;
  while(i<keys.length-2 && keys[i+1][0]<b) i++;
  const p=keys[i], q=keys[i+1], h=q[0]-p[0], t=clamp((b-p[0])/h);
  return p.map((v,j)=>mix(v,q[j],ease(t))+h*t*(1-t)*((1-t)*slopes[i][j]-t*slopes[i+1][j]));
}
const blend = (a,b,f) => [mix(a[0],b[0],f),mix(a[1],b[1],f)];
function joint(a,b,length,bend) {
  const dx=b[0]-a[0],dy=b[1]-a[1],d=Math.max(.01,Math.hypot(dx,dy));
  const h=Math.sqrt(Math.max(0,length*length-d*d*.25))*bend/d;
  return [(a[0]+b[0])/2-dy*h,(a[1]+b[1])/2+dx*h];
}
// Join reordered phrases with a short transfer of weight. Blend joint targets
// before solving the knees, keeping continuous passages and inversions intact.
function phrase(b, order, loop) {
  if (!order) return sample(b);
  const i=Math.min(7,Math.floor(b/8)), local=b-8*i;
  const start=Number(order[i])*8;
  const next=i===7 ? (loop ? Number(order[0])*8 : null) : Number(order[i+1])*8;
  if (next===null || next===start+8 || local<=7) return sample(start+local);
  if (local===8) return sample(next);
  const from=sample(start+local), to=sample(next);
  const f=ease(local-7);
  for (const j of [3,4]) to[j]+=360*Math.round((from[j]-to[j])/360);
  const pose=from.map((v,j)=>mix(v,to[j],f));
  pose[0]=from[0]; // Source time selects the physical contacts, never interpolate it.
  const hop=Math.sin(Math.PI*f);
  pose[2]+=19*hop;
  pose[6]+=22*hop;
  pose[8]+=27*hop;
  return pose;
}

export function skeleton(b, remix, loop=false) {
  let [sourceBeat,x,y,lean,yaw,lx,ly,rx,ry,lu,lf,ru,rf,nod] = phrase(b,remix?.order,loop);
  // Apply the model's accents between the base poses. The ankle targets stay
  // planted, and the handstand keeps its original hand and floor contacts.
  if (remix) {
    const i=Math.min(sections.length-1, Math.floor(b/arrangement.beatsPerPhrase));
    const accent=Number(remix.accents[i]);
    const local=b%arrangement.beatsPerPhrase;
    const fade=ease(local*2)*ease((arrangement.beatsPerPhrase-local)*2)
      * (1-ease((sourceBeat-39)/.9)*ease((47.3-sourceBeat)/.8)) * ease(63-b);
    const phase=Math.PI*(local-(accent%4)/4);
    const swing=fade*Math.sin(phase)*(accent>=4 ? -1 : 1);
    const hit=fade*(.5+.5*Math.cos(phase*2))**2;
    nod+=swing*8;
    switch(remix.steps[i]) {
      case "B": y-=hit*15; lu+=swing*19; ru-=swing*19; break;
      case "P": lu-=hit*21; lf=mix(lf,lu,.65*hit);
                ru+=hit*21; rf=mix(rf,ru,.65*hit); break;
      case "L": lean+=swing*15; yaw+=swing*18; lf+=swing*25; rf+=swing*25; break;
      case "W": lu+=swing*20; ru-=swing*20;
                lf+=fade*Math.cos(phase)*40; rf-=fade*Math.cos(phase)*40; break;
    }
  }
  b=sourceBeat;
  const flip=b>40 && b<44, facing=sin(yaw), turn=cos(yaw);
  const feet=[[lx,ly],[rx,ry]];
  if(!flip) {
    for(const [ax,ay] of feet) {
      if(ay<35) y=Math.min(y,ay+Math.sqrt(Math.max(0,136**2-(ax-x)**2)));
    }
  }
  const hip=[x,y], waist=polar(hip,-36,-lean+.32*nod);
  const shoulder=polar(waist,-39,-lean-.32*nod);
  const head=polar(shoulder,-44,-lean-.7*nod);
  const angle=lean+nod;
  const limbs=feet.map((ankle,i)=>{
    const side=i*2-1;
    const reach=Math.hypot(ankle[0]-x,ankle[1]-y);
    // Keep the legs extended as they arc overhead instead of cutting across
    // the chord between two poses. Ease out before the landing foot touches.
    const extension=ease((b-41.25)/.32)*ease((42.75-b)/.32);
    if (reach>0) ankle=blend(hip,ankle,mix(Math.min(reach,136),136,extension)/reach);
    const front=side*turn, kneeDir=clamp(.65*front+facing,-1,1);
    const knee=joint(hip,ankle,68,flip?side*.24:kneeDir);
    const toeLift=clamp(ankle[1]/15);
    const pointed=b>=24 && b<=32 ? 14 : 7;
    const toe=[ankle[0]+(front*16+facing*18)*(1-toeLift*(pointed===14 ? .58 : .1)),
      Math.max(0,ankle[1]-toeLift*pointed)];
    let upper=i?ru:lu, lower=i?rf:lf;
    const spin=ease((b-56.45)/.4)*(1-ease((b-57.75)/.5));
    const armReach=1-spin*(1-Math.abs(turn))*.75;
    let elbow=polar(shoulder,52,upper), wrist=polar(elbow,48,lower);
    let tip=polar(wrist,11,lower+clamp((lower-upper)*.19,-25,25));
    for(const p of [elbow,wrist,tip]) p[0]=mix(shoulder[0],p[0],armReach);
    if(flip) {
      const down=i?40.84:41.32, up=i?42.68:43.16;
      const plant=ease((b-down+.38)/.38)*ease((up+.38-b)/.38);
      const palm=[-side*26,0];
      wrist=blend(wrist,palm,plant);
      elbow=blend(elbow,joint(shoulder,palm,53,-side*.55),plant);
      tip=blend(tip,[-side*38,0],plant);
      tip[1]=Math.max(0,tip[1]);
    }
    return {arm:[shoulder,elbow,wrist,tip],leg:[hip,knee,ankle,toe]};
  });
  return {hip,waist,shoulder,head,angle,turn,facing,limbs};
}
