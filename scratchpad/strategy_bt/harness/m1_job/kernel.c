#include <math.h>
#include <string.h>
/* One pass per config. Signal row = d-1-delay, trade at open of day d, ret[d][i] = open d -> open d+1 (last bar: open -> close). */
void run(int T,int N,int M,const float*ret,const unsigned char*alive,const unsigned char*last,
         const short*ord,const short*cnt,const short*npos,const unsigned char*gate,const float*scale,
         int C,const int*cfg,int d0,double c,int delay,double haircut,const int*q,int Q,
         double*qsum,float*daily,float*expo,double*turn){
  for(int x=0;x<C;x++){
    const int*f=cfg+7*x; int o=f[0],K=f[1],R=f[2],g=f[3],ab=f[4],buf=f[5],v=f[6];
    int id[32],n=0,lastreb=-1000,on=0; double w[32],tt=0;
    for(int d=d0;d<T;d++){
      int s=d-1-delay; double nav=1;
      if(!gate[g*T+s]){ if(n){double t=0;for(int k=0;k<n;k++)t+=w[k]; nav-=c*t; tt+=t; n=0;} on=0; }
      else if(!on||d-lastreb>=R){
        const short*L=ord+((long)o*T+s)*M; int m=cnt[(long)o*T+s]; if(ab&&npos[(long)o*T+s]<m)m=npos[(long)o*T+s];
        int nid[32],nn=0; double nw[32],tw=scale[v*T+s]/K,t=0; int lim=buf*K<m?buf*K:m;
        if(buf>1) for(int k=0;k<n&&nn<K;k++) for(int r=0;r<lim;r++) if(L[r]==id[k]){nid[nn++]=id[k];break;}
        for(int r=0;r<m&&nn<K;r++){ int i=L[r]; if(!alive[(long)d*N+i])continue; int h=0; for(int k=0;k<nn;k++) if(nid[k]==i)h=1; if(!h)nid[nn++]=i; }
        for(int k=0;k<nn;k++){ double old=0; for(int j=0;j<n;j++) if(id[j]==nid[k]){old=w[j];w[j]=0;} nw[k]=tw; t+=fabs(tw-old); }
        for(int j=0;j<n;j++) t+=w[j];
        nav-=c*t; tt+=t; n=nn; memcpy(id,nid,sizeof id); memcpy(w,nw,sizeof w); lastreb=d; on=1;
      }
      double e=0,p=0; int m2=0; for(int k=0;k<n;k++) e+=w[k];
      for(int k=0;k<n;k++){ long z=(long)d*N+id[k]; double r=ret[z]; int L1=last[z]; if(L1) r=(1+r)*(1-haircut)*(1-c)-1;
        p+=w[k]*r; if(!L1){ id[m2]=id[k]; w[m2]=w[k]*(1+r); m2++; } else tt+=w[k]; }
      n=m2; nav*=1+p; for(int k=0;k<n;k++) w[k]/=1+p;
      double lr=log(nav); if(q[d]>=0) qsum[(long)x*Q+q[d]]+=lr;
      if(daily) daily[(long)x*T+d]=(float)lr;
      if(expo) expo[(long)x*T+d]=(float)e;
    }
    if(turn) turn[x]=tt;
  }
}
