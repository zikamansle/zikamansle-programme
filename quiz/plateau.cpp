#include<bits/stdc++.h>
using namespace std;
constexpr int W=1920,H=1080,N=W*H;
constexpr float pi=M_PI;
struct V{
 float x=0,y=0,z=0;
 V operator+(V a)const{return{x+a.x,y+a.y,z+a.z};}
 V operator-(V a)const{return{x-a.x,y-a.y,z-a.z};}
 V operator*(float a)const{return{x*a,y*a,z*a};}
 V operator*(V a)const{return{x*a.x,y*a.y,z*a.z};}
 float dot(V b)const{return x*b.x+y*b.y+z*b.z;}
 V norm()const{return *this*(1/sqrtf(dot(*this)+1e-10));}
 V ry(float a)const{return{x*cosf(a)+z*sinf(a),y,z*cosf(a)-x*sinf(a)};}
 V rx(float a)const{return{x,y*cosf(a)-z*sinf(a),z*cosf(a)+y*sinf(a)};}
 V rz(float a)const{return{x*cosf(a)-y*sinf(a),y*cosf(a)+x*sinf(a),z};}
};
float sq(float a){return a*a;}
float sat(float a){return clamp(a,0.f,1.f);}
float sm(float a){a=sat(a);return a*a*(3-2*a);}
struct vertex{V p,n;};
vector<vertex> mesh[27];float aspect[27];int tw[27],th[27];vector<unsigned char> mask[27];
void init(){
 for(int i=0;i<27;i++){
 ifstream f("m"+to_string(i),ios::binary);V a={99,99,99},b={-99,-99,-99};vertex v;
 if(i){f.read((char*)&tw[i],4);f.read((char*)&th[i],4);aspect[i]=float(tw[i])/th[i];
 mask[i].resize(tw[i]*th[i]);f.read((char*)mask[i].data(),mask[i].size());continue;}
 while(f.read((char*)&v,24)){mesh[i].push_back(v);
 a={min(a.x,v.p.x),min(a.y,v.p.y),min(a.z,v.p.z)};b={max(b.x,v.p.x),max(b.y,v.p.y),max(b.z,v.p.z)};}
 aspect[i]=(b.x-a.x)/(b.y-a.y);
 for(auto &q:mesh[i])q.p=(q.p-(a+b)*.5)*V{1/(b.x-a.x),1/(b.y-a.y),1/max(.00001f,b.z-a.z)};
 }}
V gold={1,.525,.108},ice={.09,.64,1.3},white={1,1,1},navy={.008,.026,.076},black={.004,.008,.024};
struct Scene{
vector<V> rgb=vector<V>(N);vector<float> z=vector<float>(N);
float t,yaw,pitch,F=1770,win,ang,sy,cy,sp,cp;
V cam,neon;
float jx,jy;bool mir=false;
V proj(V p){
 if(mir)p.y=.92-p.y;
 V d=p-cam;
 float xx=d.x*cy-d.z*sy, zz=-d.z*cy-d.x*sy;
 float yy=d.y*cp+zz*sp,inv=1/max(.02f,zz*cp-d.y*sp);
 return {960+jx+F*xx*inv,540+jy-F*yy*inv,inv};
}
V shade(V p,V n,int mat,V base){
 if(!mat)return base;
 V view=(cam-p).norm();float nd=abs(view.dot(n));V r=n*(2*n.dot(view))-view;
 float s=r.y+.14*r.x+.085*cosf(t*1.6+p.x*.32);
 float strip=.03+.26*sat(s+.4)+.58/(1+sq(10*(s-.32)))+.9/(1+sq(28*(s+.22)))+.7/(1+sq(15*(s-.82)));
 float key=1.6/(1+sq(8*(r.x+.45*cosf(t*.98)+.24)))+.62/(1+sq(15*(r.x-.65)));
 float rim=sq(1-nd);
 if(mat==4)return base*(.86+.44*strip+.36*key)+white*(.11*key);
 if(mat==1)return base*(.035+strip*.84+.34*key+.14*n.y)+white*(strip*key*.23+rim*.22);
 if(mat==2)return base*(.64+.32*n.z+.17*n.y+.14*key)+ice*(rim*.3);
 return base*(.4+strip+.4*key)+neon*(.022*strip*key+.13*rim);
}
void tri(V a,V b,V c,V A,V B,V C){
 if(a.z>=3||b.z>=3||c.z>=3)return;
 if(a.y>b.y){swap(a,b);swap(A,B);}if(b.y>c.y){swap(b,c);swap(B,C);}if(a.y>b.y){swap(a,b);swap(A,B);}
 int y0=max(0,(int)ceilf(a.y)),y1=min(H,(int)ceilf(c.y));if(y0>=y1)return;
 V u=b-a,v=c-a;float det=u.x*v.y-v.x*u.y;if(abs(det)<1e-6)return;
 V dx=((B-A)*v.y-(C-A)*u.y)*(1/det);float dz=(u.z*v.y-v.z*u.y)/det;
 for(int y=y0;y<y1;y++){
 float h=(y-a.y)/v.y,l=a.x+v.x*h,r=y<b.y?a.x+u.x*(y-a.y)/u.y:b.x+(c.x-b.x)*(y-b.y)/(c.y-b.y);
 int x0=max(0,(int)ceilf(min(l,r))),x1=min(W,(int)ceilf(max(l,r)));
 float depth=a.z+v.z*h+dz*(x0-l);V col=A+(C-A)*h+dx*(x0-l);
 for(int x=x0,i=y*W+x;x<x1;x++,i++,depth+=dz,col=col+dx)if(depth>z[i]){z[i]=depth;rgb[i]=col;}
 }}
void quad(V a,V b,V c,V d,V col,int m=0,V n={0,0,1}){
 V A=shade(a,n,m,col),B=shade(b,n,m,col),C=shade(c,n,m,col),D=shade(d,n,m,col);
 a=proj(a);b=proj(b);c=proj(c);d=proj(d);tri(a,b,c,A,B,C);tri(c,d,a,C,D,A);
}
void box(V p,float w,float h,float dep,V col,int m=0,float angle=0){
 V x=V{w/2,0,0}.ry(angle),y={0,h/2,0},d=V{0,0,dep/2}.ry(angle);
 quad(p-x-y+d,p+x-y+d,p+x+y+d,p-x+y+d,col,m,d.norm());
 for(float l:{-1.f,1.f}){
 V q=p+x*l;quad(q-y-d,q-y+d,q+y+d,q+y-d,col*.63,m,x.norm()*l);
 q=p+y*l;quad(q-x-d,q+x-d,q+x+d,q-x+d,col*.8,m,y.norm()*l);}
}
void label(int id,V p,float width,float depth,V col,int mat=1,float turn=0,float tilt=0){
 if(id!=0){
 float ht=id==3?.95:id>=4&&id<=6?.67:id==21?1.92:id==22?.55:id==23||id==24?.58:id==2?.42:id==26?.52:id==25?.65:id==1?.69:100;
 width=min(width,ht*aspect[id]);depth=0;mat=0;col=(id>=7&&id<=21)?V{1.6,1.02,.29}:white*1.6;
 }
 if(id){
 V x=V{width*.5f,0,0}.ry(turn),y={0,width*.5f/aspect[id],0};
 V a=proj(p-x-y),b=proj(p+x-y),c=proj(p-x+y),d=proj(p+x+y);
 int L=max(0,int(min(a.x,c.x))-1),R=min(W,int(max(b.x,d.x))+2);
 int T=max(0,int(min({a.y,b.y,c.y,d.y}))-1),B=min(H,int(max({a.y,b.y,c.y,d.y}))+2);
 if(mir)p.y=.92-p.y;
 V n=V{0,0,1}.ry(turn);float dist=(p-cam).dot(n);V xx=x.norm();
 for(int j=T;j<B;j++){
 float v=(540+jy-j)/F,h=cp+v*sp;
 for(int i=L;i<R;i++){
 float u=(i-960-jx)/F;V ray={u*cy-h*sy,v*cp-sp,-u*sy-h*cy};
 float inv=ray.dot(n)/dist;int k=j*W+i;if(inv<z[k])continue;
 V D=cam+ray*(1/inv)-p;
 int px=int((D.dot(xx)/width+.5f)*tw[id]),py=int((.5f+(mir?1:-1)*D.y*aspect[id]/width)*th[id]);
 if(px<0||py<0||px>=tw[id]||py>=th[id])continue;
 float alpha=mask[id][py*tw[id]+px]/255.f;if(!alpha)continue;
 rgb[k]=rgb[k]*(1-alpha)+col*alpha;z[k]=inv;}}
 return;}
 V scale={width,width/aspect[id],depth};
 V a[3],b[3];int i=0;for(auto &v:mesh[id]){
 V P=p+(v.p*scale).ry(turn).rx(tilt),n=v.n.ry(turn).rx(tilt);
 a[i]=proj(P);b[i]=shade(P,n,mat,col);
 if(++i==3){tri(a[0],a[1],a[2],b[0],b[1],b[2]);i=0;}}
}
void hoop(V p,float r,float w,float dep,V col,int m=0,float tilt=0,float turn=0,float start=0,float arc=2*pi,int count=144){
 auto point=[&](float a){return V{cosf(a),sinf(a),0}.rx(tilt).ry(turn);};
 V d=V{0,0,1}.rx(tilt).ry(turn),a=point(start);
 for(int i=1;i<=count;i++){
 V b=point(start+arc*i/count),u=p+a*r,v=p+b*r;
 quad(u,v,v-b*w,u-a*w,col,m,d);
 if(dep>0){quad(u,v,v-d*dep,u-d*dep,col*.55,m,(a+b).norm());
 if(w<r)quad(u-a*w,v-b*w,v-b*w-d*dep,u-a*w-d*dep,col*.72,m,(a+b).norm()*-1);}
 a=b;}
}
void stage(){
 for(int i=-42;i<=42;i++){
 float a=i*.049f;V p=V{0,0,-13.f}.ry(a);
 float h=10+2*cosf(4*a+t*.5);
 box(p+V{0,6,0},.626,16,.47,navy*(1+.65*cosf(i*.74+t)),3,a);
 V q=p+V{0,0,.32}.ry(a);
 box(q+V{0,h/2,0},.044,h,.06,neon*(.36+.32*cosf(i*.47+t*1.7)),0,a);
 if(i%5==0){
 box(q+V{0,6,0},.32,14,.32,black,3,a);
 box(q+V{0,6,.22}.ry(a),.045,14,.04,gold*1.8,0,a);}
 for(int j=0;j<20;j++){
 V k=q+V{.18f,j*.32f+2.7f,.06f}.ry(a);
 box(k,.045,.045,.03,ice*(.2+.22*cosf(t*1.8+i+j*.41)),0,a);}
 }
 for(float y:{.2f,.55f,1.3f,2.2f,9.3f,10.5f,11.3f,12.4f}){
 hoop({0,y,0},12,1,.28,navy,3,-pi/2,0,pi*.02,pi*.96);
 hoop({0,y+.016f,0},11.03,.095,.075,(y==2.2f||y>10?gold:neon)*2,0,-pi/2,0,.02*pi,.96*pi);}
 for(int j=0;j<3;j++){
 float r=10-j*.65;
 hoop({0,0,-3},r,.54,.56,navy*1.5,3,0,0,0,pi);
 hoop({0,0,-2.97f},r,.045,.04,(j==1?gold:neon)*2,0,0,0,0,pi);
 for(int i=0;i<96;i++)hoop({0,0,-2.94f},r-.14,.22,0,(j==1?gold:neon)*(.5+.48*cosf(i*.28+t*1.5+j)),0,0,0,pi*i/96,.006,1);}
 if(mir)return;for(int i=0;i<3;i++){
 float r=8.65-i*.53,y=.14+.16*i;
 hoop({0,y,0},r,i==2?.09f:.74f,.16,black,3,-pi/2);
 hoop({0,y+.005f,0},r,.033,.055,(i==1?gold:neon)*2,0,-pi/2);}
}
void crown(V p,float r){
 float a=t*.95;
 for(int j=0;j<2;j++)hoop(p+V{0,j*.26f,0},r,.17,.1,gold,1,-pi/2);
 hoop(p+V{0,.23,0},r-.025,.1,.25,gold*.76,1,-pi/2);
 for(int i=0;i<12;i++){
 float u=a+i*pi/6;
 auto pt=[&](float x,float y,float k){return p+V{0,y,r*k}.ry(u+x);};
 V peak=pt(0,1.18,1.13),l=pt(-pi/12,.23,1),b=pt(0,.23,1.04),rr=pt(pi/12,.23,1);
 quad(l,b,peak,peak,gold,1,V{0,.25,1}.ry(u-.4));quad(b,rr,peak,peak,gold,1,V{0,.25,1}.ry(u+.4));
 hoop(peak,.085,.085,.04,gold*1.6,1,0,u,0,2*pi,16);
 hoop(pt(0,.13,1.015),.09,.09,.04,ice,1,0,u,0,2*pi,8);}
}
void show(){
 if(t<3.22||t>=32.7){
 float a=t<3.22?t:t-32.7+1;
 V p={0,4.48,0};
 for(int i=0;i<3;i++){
 float u=.33*sinf(a*2+i*1.6f),v=.33*cosf(a*2+i*1.2f);
 hoop(p,4.5+i*.32,.126,.15,gold,1,u,v);
 hoop(p,4.54+i*.32,.03,.02,ice*2,0,u,v);}
 label(0,p+V{0,-.17,1.6},7.98,.75,gold,1,-.55*(1-sm(a/.95)));
 label(1,p+V{0,2.62,2.3},1.42,.24,white,2);
 label(t>32?25:2,p+V{0,-2.85,2.4},t>32?3.04:4.18,.12,white,2);
 return;}
 if(t<25.1){
 V q={0,7.98,0};
 box(q,16.9,1.64,.42,black,0);
 box(q+V{0,-.82,.16},16.9,.028,.08,gold*2);
 label(3,q+V{0,0,.31},15.85,.095,white,2);
 V p={0,5.48,1};
 hoop(p,1.51,1.51,.44,navy,3);
 hoop(p+V{0,0,.03},1.5,.044,.02,gold,1);
 for(int j=0;j<60;j++)hoop(p+V{0,0,.05},1.38,.092,0,ice*.72,0,0,0,j*pi/30,.018,1);
 float f=sat((25-t)/10);
 hoop(p+V{0,0,.08},1.39,.11,.015,t<22?ice*2:gold*2,0,0,0,pi/2,2*pi*f);
 int n=clamp(int(ceil(24.99-t)),1,10);
 label(t<14.99?10:n+10,p+V{0,0,.19},(t<14.99?.83f:1.16f*aspect[10+n])*(1+.09*expf(-8*(t-floorf(t)))),.21,gold,4);
 for(int i=0;i<3;i++){
 float h=sm((t-6.46-1.94*i)/.66);if(h<=0)continue;
 float a=(1-i)*.205,drop=4.8*(1-h);
 V b={(i-1)*5.35f,1.92f-drop,1.9f+(i!=1?.55f:0.f)};
 auto pt=[&](float y,float z){return b+V{0,y,z}.ry(a);};
 box(pt(-.89,0),3.7,1.27,1.47,navy,3,a);
 box(pt(-1.33,0),4.3,.21,1.8,neon*1.52,0,a);
 box(b,4.94,1.51,1.3,gold,1,a);
 box(pt(0,.1),4.87,1.435,1.24,black,0,a);
 box(pt(-.72,.73),4.74,.038,.06,ice*1.7,0,a);
 label(4+i,pt(0,.81),4.39,.106,white,2,a);
 hoop(pt(1.27,.51),.692,.692,.46,gold,4,0,a);
 hoop(pt(1.27,.54),.618,.618,.02,black,3,0,a);
 label(7+i,pt(1.27,.63),.59*aspect[7+i],.12,gold,4,a);}
 }else{
 label(26,{0,7.96,.14},3.5,.1,white,2);
 box({0,6.67,.36},6,.9,.42,black);label(22,{0,6.67,.9},4.7,.16,white,2);
 box({0,4.76,.36},13.6,2.88,.42,black);label(21,{0,4.72,1},10.8,.66,gold,1);
 box({0,2,0},13.6,2.02,.58,black,0);
 box({0,3.01,.31},13.6,.044,.08,gold*2);
 label(23,{0,2.42,.45},12.9,.12,white,2);
 label(24,{0,1.6,.45},12.9,.12,white,2);
 }}
void lights(){
 for(int i=-5;i<=5;i++){
 float a=i*.255;V p=V{0,9.7,-9.6}.ry(a);
 V end=p+V{7.7f*sinf(t*1.35+i*.88),-9.7,7.3};
 if(i==0)continue;
 V A=proj(p),B=proj(end);
 float dx=(B.x-A.x)/(B.y-A.y);
 if(B.y<=A.y)continue;
 for(int y=max(0,int(A.y));y<min(float(H),B.y);y++){
 float h=(y-A.y)/(B.y-A.y),x0=A.x+(y-A.y)*dx,w=8+145*h;
 for(int x=max(0,int(x0-w));x<min(float(W),x0+w);x++){
 int k=y*W+x;if(z[k]>.046)continue;
 float f=(x-x0)/w;
 rgb[k]=rgb[k]+(i%2?neon:white)*(.80*sq(1-f*f)*(1-h)/(1+4*h));}}
 for(int y=max(0,int(A.y-92));y<min(float(H),A.y+92);y++)for(int x=max(0,int(A.x-156));x<min(float(W),A.x+156);x++){
 float d=sq(x-A.x)+sq(y-A.y);
 if(z[y*W+x]<.046)rgb[y*W+x]=rgb[y*W+x]+neon*(5/(1+d*.018)+.95/(1+sq((x-A.x)/48)+sq((y-A.y)/1.9)));}}
}
void make(float sec,unsigned char *out){
 t=sec;win=sm((t-24.65)/.55)*(1-sm((t-32.4)/.48));neon=ice*(1-win)+gold*win;
 float q=1-sm(t/1.53),f=t<3.22?3.22-t:t<25.1?25.1-t:32.7-t;
 float orbit=t<3.22?.77*q-.17*sin(t*1.25):t>32.69?-.3+.22*(t-32.7):t>=25.1?.23*cosf((t-25.1)*.52):.088*sinf(.6*t);
 float dist=t<3.22?19.65-11.2*q:t>=32.7?20.8-(t-32.7):t>=25.1?19.9-1.6*sm((t-25)/7):19.94+.36*cosf(t*.58);
 float height=5.7+1.42*cosf(t*.8)-3*q;
 yaw=orbit;cam=V{0,height,dist}.ry(yaw);pitch=atanf((height-4.32f)/dist);sy=sinf(yaw);cy=cosf(yaw);sp=sinf(pitch);cp=cosf(pitch);
 fill(rgb.begin(),rgb.end(),V{.002,.005,.023});fill(z.begin(),z.end(),0);
 mir=true;stage();show();mir=false;
 for(int y=0;y<H;y++){
 float v=(540-y)/F;
 if(v*cp>=sp)continue;
 float d=(height-.46)/(sp-v*cp);
 for(int x=0;x<W;x++){
 int k=y*W+x;float r=sqrtf(sq((x-960)*d/F)+sq(dist-d*(cp+v*sp)));
 if(r>13)continue;
 z[k]=1/d;rgb[k]=rgb[k]*(r<7.5?.24:.12)+navy*.12;
 if(r>9&&abs(r-roundf(r))<.035)rgb[k]=neon*.72;
 }}
 stage();show();lights();
 const int S=6,X=W/S,Y=H/S;
 vector<V> glow(X*Y),tmp(X*Y);
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
 V v=rgb[y*W+x];if(v.x+v.y+v.z>.82)glow[y/S*X+x/S]=glow[y/S*X+x/S]+v*(1.f/(S*S));}
 for(int r:{2,4,5}){
 for(int y=0;y<Y;y++)for(int x=0;x<X;x++){V sum;for(int a=max(0,x-r);a<=min(X-1,x+r);a++)sum=sum+glow[y*X+a];tmp[y*X+x]=sum*(1.f/(2*r+1));}
 for(int y=0;y<Y;y++)for(int x=0;x<X;x++){V sum;for(int a=max(0,y-r);a<=min(Y-1,y+r);a++)sum=sum+tmp[a*X+x];glow[y*X+x]=sum*(1.f/(2*r+1));}}
 if(t>=25.1&&t<32.8){
 for(int i=1;i<=360;i++){
 float h=t-25.1f-(i%73)*.038f;if(h<0)continue;
 float x=960+((i%2)?1:-1)*(1040-h*(150+130*cosf(i*15.f))),y=1020-h*(850+400*sinf(i*13.9))+226*h*h;
 if(x<8||x>=W-8||y<8||y>=H-8||abs(x-960)<620)continue;
 for(int l=-5;l<=5;l++)for(int j=-5;j<=5;j++){
 float a=t*7+i,b=l*cosf(a)+j*sinf(a),c=j*cosf(a)-l*sinf(a);
 int k=(int(y)+j)*W+int(x)+l;
 rgb[k]=rgb[k]+gold*(max(0.f,1-sq(b/4)-sq(c/1.82))*(1.3+cosf(a)));}}}
 float fade=sm(t/.24)*sm((35-t)/.42);
 for(float a:{3.22f,25.1f,32.7f}){float u=abs(t-a);if(u<.36){
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
 float h=abs(x-960+(y-540)*.49-(t-a)*7700);
 int k=y*W+x;
 rgb[k]=rgb[k]+(a==3.22?ice:gold)*(2.2*sq(sat(1-u/.22))+4/(1+sq(h/100)));}}}
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
 int i=y*W+x;
 V c=rgb[i];if(x>0&&x<W-1&&y>0&&y<H-1)c=c*.58+(rgb[i-1]+rgb[i+1]+rgb[i-W]+rgb[i+W])*.105;
 c=(c+glow[y/S*X+x/S]*.155)*(.84-.26*(sq((x-960)/960.f)+sq((y-540)/540.f)));
 int k=3*i;for(float l:{c.x,c.y,c.z}){l=max(0.f,l);out[k++]=min(255.f,fade*305*sqrtf(l*l/(l*l+.21*l+.15)));}}
}
};
int main(int argc,char**argv){
 init();int b=argc>1?atoi(argv[1]):0,e=argc>2?atoi(argv[2]):875;
 #pragma omp parallel num_threads(6)
 {
 Scene sc;vector<unsigned char> data(3*N);
 #pragma omp for ordered schedule(dynamic)
 for(int i=b;i<e;i++){
 static thread_local vector<unsigned short> sums(N*3);
 for(int j=0;j<4;j++){
 sc.jx=((j*3)%4-1.5)*.24;sc.jy=((j*2+j/2)%4-1.5)*.24;
 sc.make((i+(j-1.5)*.115f)/25.f,data.data());
 for(int p=0;p<3*N;p++)sums[p]=(j?sums[p]:0)+data[p];}
 for(int p=0;p<3*N;p++)data[p]=(sums[p]+2)>>2;
 #pragma omp ordered
 {fwrite(data.data(),1,3*N,stdout);if(i%50==0)fprintf(stderr,"%d\n",i);}
 }}
}
