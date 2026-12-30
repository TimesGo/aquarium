/* 青麒麟在砂面和礁石间短程觅食。地形取场景的碰撞距离场，游向交给原有的掌舵和整鱼碰撞。 */
import { MathUtils, Vector3 } from 'three';

const { clamp, smoothstep } = MathUtils, face = new Vector3(), lip = new Vector3();

/** 向下试探石面。用下移时距离变小的方向分辨岩台、竖壁和悬顶。砂面始终兜底。
 * 搜索距离只到鱼身下方约两个体高。沿鱼腹和吻端各取一次，避免在礁沿外悬空啄食。 */
function ledge(space,x,y,z,h){
  const bed = space.ground(x,z), field = space.field;
  if(!field.count || field.dist(x,y,z)>2.2*h) return bed;
  const step = 0.5*h;
  let prev = field.dist(x,y+step,z);
  for(let j=0;j<=4;j++){
    const at = y-j*step;
    if(at<bed) break;
    const d = field.dist(x,at,z);
    if(d<step*0.57 && prev-d>step*0.26){
      return Math.max(bed,at-clamp(d*step/(prev-d),-step,step));
    }
    prev = d;
  }
  return bed;
}

// 胸鳍划过的两侧与尾部也要有空间。只朝下找能承托的表面，不能为藏身的洞顶向上钻。
function floorForTurn(space,p,h){
  const radius = 1.55*h;
  if(space.field.dist(p.x,p.y,p.z)>radius+2*h) return space.ground(p.x,p.z);
  let y = space.ground(p.x,p.z);
  for(let j=0;j<8;j++){
    const x = p.x+radius*Math.cos(j*Math.PI/4), z = p.z+radius*Math.sin(j*Math.PI/4);
    const bottom = ledge(space,x,p.y+h,z,h);
    y = Math.max(y,bottom-0.55*h);
  }
  return y;
}

export function survey(view,sim,i,dt){
  const a = view.attention[i], p = sim.pos[i], h = view.spec.H*sim.growth[i];
  const run = 0.4*view.spec.L*sim.growth[i], k = 1-Math.exp(-dt*9);
  view.facing(sim,i,face);
  const step = run/Math.max(0.5,Math.hypot(face.x,face.z));
  const bed = ledge(view.space,p.x,p.y,p.z,h);
  const front = ledge(view.space,p.x+face.x*step,p.y,p.z+face.z*step,h);
  a.bed = Math.max(bed,floorForTurn(view.space,p,h));
  const level = 1-smoothstep(p.y-a.bed,1.25*h,2.7*h);
  a.level += k*(level-a.level);
  const slope = (front-bed)/run;
  a.slope += k*(clamp(slope,-0.32,0.25)*(1-smoothstep(Math.abs(slope),0.42,1))-a.slope);
  const nose = view.mouth(sim,i,face,lip);
  const gap = Math.min(nose.y-view.space.ground(nose.x,nose.z),view.space.field.dist(nose.x,nose.y,nose.z));
  return level*(1-smoothstep(p.y-front,h,1.65*h))*(1-smoothstep(gap,0.98*h,1.48*h));
}

/** 在同一块礁石周围停留过久，沿着可通行的岩坡换一个觅食点。
 * 每隔半个体长检查一次净空，能顺着砂面走就不特意上浮。 */
function nextPatch(view,sim,i,a,L,h){
  const S = view.space, p = sim.pos[i], nose = sim.smv[i], to = view.dest[i];
  let best = -Infinity;
  for(let k=0;k<12;k++){
    const angle = (k+a.phase)*Math.PI/6, x = Math.cos(angle), z = Math.sin(angle);
    let y = p.y, room = 1.4;
    for(let j=1;j<=4;j++){
      const px = p.x+0.5*L*j*x, pz = p.z+0.5*L*j*z;
      // 查前路最低能从哪个高度通过。上一步过不去时，从稍高处重新找。
      const bed = S.ground(px,pz);
      y = Math.max(y,bed+h,a.blocked ? p.y+2*h : p.y);
      for(let n=0;n<4 && S.field.dist(px,y,pz)<h;n++) y += h*0.7;
      room = Math.min(room,(S.top-y)/h,S.field.dist(px,y,pz)/h,
        (view.lim.x-Math.abs(px))/h,(view.lim.z-Math.abs(pz))/h);
    }
    const rise = (y-p.y)/h;
    // 同样能通过时，优先还贴着礁面的去处，避免换觅食点后悬在开阔水层。
    const tx = p.x+2*L*x, tz = p.z+2*L*z;
    const gap = Math.min(y-S.ground(tx,tz),S.field.dist(tx,y,tz))/h;
    const score = room+0.36*(x*nose.x+z*nose.z)-0.14*rise-0.45*smoothstep(gap,1.2,3.5);
    if(score>best){ best = score; to.set(tx,Math.min(y,p.y+(a.blocked ? L : 2.5*h)),tz); }
  }
  a.patch.copy(p);
  a.travel = 3.1;
}

/** 受到惊扰、改变目标或停在砂面休息时不推走鱼。 */
export function browse(view,sim,i,dt,active){
  const a = view.attention[i], p = sim.pos[i], L = view.spec.L*sim.growth[i];
  if(!active){
    a.travel = 0;
    if(!sim.still[i]) view.held[i] = 0;
    return;
  }
  const goal = view.dest[i];
  if(a.travel>0){
    a.travel = Math.max(0,a.travel-dt);
    if(Math.hypot(goal.x-p.x,goal.z-p.z)<0.5*L) a.travel = 0;
    if(!a.travel){
      a.blocked = Math.hypot(p.x-a.patch.x,p.z-a.patch.z)<0.6*L;
      a.patch.copy(p);
    }
    return;
  }
  if(!view.held[i] || p.distanceToSquared(a.patch)>0.56*L*L){
    if(view.held[i]) a.blocked = false;
    a.patch.copy(p);
    view.held[i] = 0;
  }
  view.held[i] += dt;
  if(view.held[i]>5.5+1.8*a.phase && a.dip<0.08){
    nextPatch(view,sim,i,a,L,view.spec.H*sim.growth[i]);
    view.held[i] = 0;
  }
}

export function changePatch(view,sim,i,dt){
  const p = sim.pos[i], v = sim.vel[i], to = view.dest[i];
  const d = Math.max(0.01,Math.hypot(to.x-p.x,to.z-p.z));
  const speed = view.spec.maxSpeed*0.80/d, k = 1-Math.exp(-dt*8);
  v.x += ((to.x-p.x)*speed-v.x)*k;
  v.z += ((to.z-p.z)*speed-v.z)*k;
}
