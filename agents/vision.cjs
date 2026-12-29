'use strict';
// Every decision uses only screen pixels and the preceding decision's memory.
module.exports=function decide({id,n,width,height,rgba,prev={}}){
  const offset=(x,y)=>4*(Math.min(height-1,Math.floor((y+.5)*height/100))*width+Math.min(width-1,Math.floor((x+.5)*width/100)));
  function red(x,y){
    const k=offset(x,y),r=rgba[k],g=rgba[k+1],b=rgba[k+2];
    return r>110&&r>g*1.54&&b>g*1.09&&r>b*1.28;
  }
  const cave=/udcave/i.test(String(id).replace(/[^a-z]/gi,''));
  if(!cave){
    // Estimate the horizontal footprint of each visible arrow. A full row of
    // six pixels, or several close rows, distinguish heads from loose sparks.
    const hazards=[];
    for(let j=0;j<17;j++){
      const x=2+6*j;
      let last=-10,proximity=60;
      for(let y=17;y<=83;y++){
        let count=0;
        for(let xx=Math.max(x-3,0);xx<=Math.min(x+2,99);xx++)if(red(xx,y))count++;
        if(count>=2){
          if(count>=4||y-last<=1)proximity=Math.min(proximity,Math.abs(y-49.5),Math.abs(last-49.5));
          last=y;
        }
      }
      if(proximity<50)hazards.push([x,proximity]);
    }
    const old=prev.x??50;
    let best=old,cost=Infinity;
    for(let x=2;x<99;x++){
      let c=.003*Math.abs(x-old)+.0009*Math.abs(x-50);
      for(const [a,d] of hazards){
        const dx=Math.abs(a-x),near=Math.exp(-Math.max(0,d-4)*.29);
        c+=near*(dx<5?2000:dx<6?21:Math.max(0,15-dx)**2*.012);
      }
      if(c<cost){best=x;cost=c}
    }
    return {x:best/100,y:.5,down:true,mem:{x:best}};
  }
  let sum=0,cnt=0;
  // The dominant neutral tone around the centre is background, except
  // in dark mode where the background is blue.
  let light=0;
  for(let x=4;x<96;x+=3){const k=offset(x,48);if(rgba[k]>220&&rgba[k+1]>220)light++}
  // The left player's sprite is grey and occupies four rows at the bottom.
  for(let y=88;y<=91;y++)for(let x=0;x<50;x++){
    const k=offset(x,y),r=rgba[k],g=rgba[k+1],b=rgba[k+2];
    if(Math.abs(r-g)<8&&Math.abs(g-b)<8&&((r>87&&r<109)||(r>222&&light<3))){
      sum+=x;cnt++;
    }
  }
  let player=prev.p??25;
  if(cnt>=3&&cnt<12)player=sum/cnt+.5;
  // Mirror the right corridor onto the left. Fit a reachable interval to
  // each pair of red rows, allowing half a column of travel per row ahead.
  let lo=2.3,hi=47.7,wl=0,wh=0,wt=0,gold=0,gw=0;
  for(let d=-2;d<=50;d++){
    let left=0,right=50;
    for(const side of [0,1]){
      const y=side?10+d:89-d;
      let l=0,r=50;
      const blocked=i=>red(side?99-i:i,y);
      while(l<50&&blocked(l))l++;
      while(r>0&&blocked(r-1))r--;
      if(l>=r||r-l<5)continue;
      left=Math.max(left,l);right=Math.min(right,r);
      if(d>=-1&&d<=20){
        for(let i=l;i<r;i++){
          const k=offset(side?99-i:i,y);
          if(rgba[k]>224&&rgba[k+1]>148&&rgba[k+2]<63){
            let w=1/(3+Math.abs(d));
            gold+=w*(i+.5);gw+=w;
          }
        }
      }
    }
    if(right-left<5||left===0&&right===50)continue;
    const allowance=Math.max(0,d-5)*.43;
    lo=Math.max(lo,left+2.8-allowance);hi=Math.min(hi,right-2.8+allowance);
    const w=Math.exp(-Math.abs(d-8)/9);
    wl+=w*left;wh+=w*right;wt+=w;
  }
  let target=wt?(wl+wh)/(2*wt):25;
  if(gw>0)target=gold/gw;
  target=lo<hi?Math.max(lo,Math.min(hi,target)):(lo+hi)*.5;
  const down=player<target;
  return {x:.5,y:.5,down,mem:{p:player+(down?.5:-.5),target,lo,hi}};
};
