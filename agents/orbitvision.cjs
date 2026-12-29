module.exports = function decide({id,n,width,height,rgba,prev}) {
  prev=prev||{};
  let pts=[],dark=0,light=0,ax=0,ay=0,ac=0;
  const rgb=new Uint8Array(10000);
  for(let y=0;y<100;y++)for(let x=0;x<100;x++){
    let i=4*(Math.floor((y+.5)*height/100)*width+Math.floor((x+.5)*width/100));
    let r=rgba[i],g=rgba[i+1],b=rgba[i+2];
    if(r<12&&g>155&&g<185&&b>235){ax+=x;ay+=y;ac++}
    else if((Math.abs(r-150)<4&&Math.abs(g-159)<4&&Math.abs(b-209)<4)||
            (Math.abs(r-31)<4&&Math.abs(g-40)<4&&Math.abs(b-90)<4))pts.push([x,y]);
    else if(Math.abs(r-g)<3&&Math.abs(b-g)<3){
      if(Math.abs(r-97)<4){rgb[100*y+x]=1;dark++}
      if(Math.abs(r-238)<4){rgb[100*y+x]=2;light++}
    }
  }
  const mem={last:prev.last??-99,sign:prev.sign||1};
  const wait={x:.5,y:.5,down:false,mem};
  if(ac<3||pts.length<48)return wait;
  ax/=ac;ay/=ac;
  const black=light>3000?1:2;
  let mx=0,my=0,xx=0,xy=0,yy=0;
  for(const [x,y] of pts){mx+=x;my+=y}
  mx/=pts.length;my/=pts.length;
  for(const [x,y] of pts){xx+=(x-mx)**2;yy+=(y-my)**2;xy+=(x-mx)*(y-my)}
  let a=.5*Math.atan2(2*xy,xx-yy);
  if(Math.cos(a)*(mx-ax)+Math.sin(a)*(my-ay)<0)a+=Math.PI;
  const u=Math.cos(a),v=Math.sin(a);
  mem.a=a;
  let da=prev.a==null?0:Math.atan2(Math.sin(a-prev.a),Math.cos(a-prev.a));
  if(Math.abs(da)>.006&&Math.abs(da)<.15) mem.sign=Math.sign(da);
  const speed=Math.abs(da)<.13&&Math.abs(da)>.005?Math.abs(da):.033;
  mem.omega=(prev.omega||speed)*.65+speed*.35;
  if(v>-.20||n-mem.last<22||ay<22)return wait;
  const anchorX=mx+u*((ax-mx)*u+(ay-my)*v-10);
  const anchorY=my+v*((ax-mx)*u+(ay-my)*v-10);
  const next=a+mem.sign*Math.min(.13,mem.omega);
  const nx=Math.cos(next),ny=Math.sin(next);
  const hits=[];
  for(let i=800;i<9900;i++){
    if(rgb[i]!==black)continue;
    let q=[i],x0=99,y0=99,x1=0,y1=0;
    rgb[i]=0;
    for(let j=0;j<q.length;j++){
      const k=q[j],x=k%100,y=Math.floor(k/100);
      x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y);
      for(let z of [k-1,k+1,k-100,k+100]){
        if(z>=800&&rgb[z]===black&&Math.abs(z%100-x)<=1){rgb[z]=0;q.push(z)}
      }
    }
    const w=x1-x0+1,h=y1-y0+1;
    if(w<8||h<8||w>24||h>24||Math.abs(w-h)>5||q.length<47||y0<=8)continue;
    let cx=(x0+x1)*.5,cy=(y0+y1)*.5,R=(w+h)/4-1.5;
    let dx=cx-anchorX,dy=cy-anchorY;
    const dist=dx*nx+dy*ny,err=Math.abs(dx*ny-dy*nx);
    let near=0;
    for(let k of q){
      const px=k%100-anchorX,py=Math.floor(k/100)-anchorY;
      if(Math.abs(px*ny-py*nx)<1.55&&px*nx+py*ny>9)near++;
    }
    if(dist>13&&dy<-8&&err<R+.7&&near>=5)hits.push({cx,cy,dist,err,R});
  }
  if(!hits.length)return wait;
  const t=hits.sort((a,b)=>b.dist-a.dist)[0];
  if(t.err>t.R*.84&&hits.length<2&&ay<86)return wait;
  mem.last=n;mem.sign*=-1;delete mem.a;
  return {x:t.cx/100,y:t.cy/100,down:true,mem};
};
