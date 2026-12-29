module.exports=function decide({id,n,width,height,rgba,prev={}}){
  // Locate the player and the two sprite palettes in the previous frame.
  let lx=100,rx=-1,lo=100,hi=-1,pts=0;
  const coins=[],spikes=[];
  for(let y=0;y<100;y++)for(let x=0;x<100;x++){
    const k=4*(Math.floor((y+.5)*height/100)*width+Math.floor((x+.5)*width/100));
    const r=rgba[k],g=rgba[k+1],b=rgba[k+2];
    if(g>140&&r<115&&b<122&&g-r>50){lx=Math.min(lx,x);rx=Math.max(rx,x);lo=Math.min(lo,y);hi=Math.max(hi,y);pts++;continue}
    const list=r>212&&g<68&&b>64?spikes:r>240&&g>164&&g<221&&b<42?coins:null;
    if(!list)continue;
    let p=null;
    for(let j=list.length-1;j>=0;j--){
      let q=list[j];if(y-q.y0<=5&&x>=q.x0-1&&x<=q.x0+5){p=q;break}
    }
    if(!p)list.push(p={x0:x,y0:y,x:0,y:0,c:0});
    p.x+=x;p.y+=y;p.c++;
  }
  for(let list of [spikes,coins])for(let i=list.length-1;i>=0;i--){
    let p=list[i];
    if(p.c<5)list.splice(i,1);
    else{p.x=p.x/p.c+.8;p.y=p.y/p.c+.8}
  }
  let x=prev.x??10,y=prev.y??20,v=prev.v||0,r=prev.r||1,rv=prev.rv||0;
  if(pts>10&&hi<99&&lo>0){
    let ey=(hi+lo)/2+1-y;
    if(Math.abs(ey)>1.15){y+=ey*.72;v+=Math.max(-.13,Math.min(.13,ey*.06))}
    let ex=(rx+lx)/2+1-x;
    if(Math.abs(ex)>1.2)x+=ex*.75;
  }
  const d=1+n/3600,root=Math.sqrt(d);
  let best=-Infinity,down=false;
  // Receding horizon. Enumerate the current hold and the timing and length
  // of the next tap. All collision estimates use the visible sprite centers.
  const horizon=36;
  const moves=[];
  if(prev.down)for(let hold of [1,2,4,6,8,11,14,17,21])moves.push([0,hold]);
  for(let wait=prev.down?1:0;wait<=19;wait+=wait<5?1:2)
    for(let hold of [1,5,9,13,16,19,23])moves.push([wait,hold]);
  moves.push([99,1]);
  for(let [wait,hold] of moves){
    let Y=y,V=v,R=r,A=rv,held=!!prev.down,score=0,seen=0;
    for(let t=0;t<horizon;t++){
      let press=t>=wait&&t<wait+hold;
      if(t>wait+hold&&V>1.35&&Y>34)press=true;
      if(V>2.15&&t>wait+1)press=true;
      if(press){
        if(!held)V-=root*2;
        V-=root*.03;A+=d*.08;R+=A;
      }else{V+=root*.12;R+=(1-R)*.04*d;A=0}
      held=press;Y+=V;
      const ahead=x+(t+1)*d,weight=1-.016*t;
      if(Y<2||Y>98||R>28){score-=3000*weight;break}
      let near=99;
      for(let p of spikes){
        const dx=p.x-ahead;
        if(dx>38||dx< -38)continue;
        let gap=Math.sqrt(dx*dx+(Y-p.y)**2)-R;
        if(gap<near)near=gap;
      }
      if(near<7.8){score-=6500*weight;break}
      if(near<13)score-=weight*(13-near)*.93;
      let target=55,closest=99;
      for(let j=0;j<coins.length;j++){
        let c=coins[j],dx=c.x-ahead;
        if(dx< -32||dx>35)continue;
        if(dx>0&&dx<closest){target=c.y;closest=dx}
        if(seen&(1<<j))continue;
        const dy=c.y-Y,dist=Math.sqrt(dx*dx+dy*dy);
        if(Math.abs(dist-R)<4.1){
          score+=(R+1)*weight*1.7;seen|=1<<j;
        }
      }
      const apex=Y-(V<0?V*V/(.24*root):0);
      score-=weight*(.016*Math.abs(target-Y)+.12*Math.max(0,R-16)+.34*Math.max(0,11-apex)+.33*Math.max(0,Y-88)+.10*Math.max(0,Math.abs(V)-2.4));
      if(near>16)score+=weight*Math.min(R,12)*.035;
      if(score< -1200)break;
    }
    if(score>best){best=score;down=wait===0}
  }
  if(down){if(!prev.down)v-=2*root;v-=.03*root;rv+=.08*d;r+=rv}
  else{v+=.12*root;rv=0;r+=(1-r)*.04*d}
  x+=d-Math.max(0,x-20)*.2;y+=v;
  return {x:.5,y:.5,down,mem:{x,y,v,r,rv,down}};
};
