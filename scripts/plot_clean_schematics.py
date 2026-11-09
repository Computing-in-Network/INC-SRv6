#!/usr/bin/env python3
"""Publication vector schematics. Run on node09, per AGENTS.md."""
from pathlib import Path
from math import hypot
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Ellipse
OUT = Path(__file__).resolve().parents[1] / 'paper' / 'figures'
INK, BLUE, GREEN, RED = '#263445', '#176B9B', '#287A63', '#B74747'
plt.rcParams.update({'font.family':'DejaVu Sans', 'font.size':10,
    'text.color':INK, 'pdf.fonttype':42, 'ps.fonttype':42,
    'svg.fonttype':'none', 'savefig.dpi':220})
def canvas(height=3.5):
    fig, ax = plt.subplots(figsize=(7.2,height))
    fig.subplots_adjust(left=.02,right=.98,bottom=.03,top=.97)
    ax.set(xlim=(0,10),ylim=(0,height/7.2*10),aspect='equal'); ax.axis('off')
    return fig,ax
def text(ax,x,y,label,size=10,color=INK,**kw):
    ax.text(x,y,label,ha='center',va='center',fontsize=size,color=color,**kw)
def arrow(ax,a,b,color=BLUE,dashed=False):
    ax.annotate('',xy=b,xytext=a,arrowprops={'arrowstyle':'-|>','color':color,
        'lw':1.4,'linestyle':'--' if dashed else '-', 'shrinkA':2,'shrinkB':2})
def node(ax,x,y,label,color=INK):
    ax.add_patch(Circle((x,y),.21,fc='white',ec=color,lw=1.3,zorder=3))
    text(ax,x,y,label,10,color,zorder=4)
def save(fig,stem):
    OUT.mkdir(parents=True,exist_ok=True)
    for ext in ('pdf','svg','png'): fig.savefig(OUT/f'{stem}.{ext}',facecolor='white')
    plt.close(fig)
def scenario():
    fig,ax=canvas(3.3)
    text(ax,5,4.2,'Dynamic UAV mesh · illustrative path',11,weight='bold')
    pts=[(1,2.4,'S'),(3.5,3.2,'A'),(6.5,3.2,'B'),(9,2.4,'D')]
    ax.add_patch(Ellipse((5,2.1),3.4,1.25,fc='#F9EEEE',ec=RED,lw=1,ls='--'))
    text(ax,5,2.1,'Relay outage',10,RED)
    for a,b in zip(pts,pts[1:]):
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = hypot(dx, dy)
        ux, uy = dx/length*.25, dy/length*.25
        arrow(ax,(a[0]+ux,a[1]+uy),(b[0]-ux,b[1]-uy))
        arrow(ax,(b[0],b[1]-.34),(a[0],a[1]-.34),GREEN,True)
    for x,y,label in pts: node(ax,x,y,label)
    text(ax,5,.95,'Blue: EXPLORE / DATA     Dashed green: reverse ACK',9)
    text(ax,5,.40,'200 UAVs · 1500 × 1500 × 300 m · contact range 220 m',9)
    save(fig,'fig1_uav_srv6_scenario')
def mechanism():
    fig,ax=canvas(4.1)
    text(ax,5,5.3,'SRH pointer states on S → A → B → D',11,weight='bold')
    text(ax,5,4.85,'At every state: IPv6.DA = segment_list[SL]',10,BLUE)
    rows=[['Forward arrival','Segment list (index 0 → LastEntry)','SL / DA'],
          ['S (origin)','[D, …, S]','16 / S'],['A','[D, …, A, S]','15 / A'],
          ['B','[D, …, B, A, S]','14 / B'],['D (compacted)','[D, B, A, S]','0 / D'],
          ['Reverse ACK','[S, A, B, D] (fixed)','2 / B → 1 / A → 0 / S']]
    table=ax.table(cellText=rows,colWidths=[.23,.44,.33],cellLoc='center',bbox=[.02,.24,.96,.53])
    table.auto_set_font_size(False); table.set_fontsize(9)
    for (r,c),cell in table.get_celld().items():
        cell.set_edgecolor('#D4DCE3');cell.set_linewidth(.6)
        cell.set_facecolor('#EDF4F8' if r==0 else 'white')
        if r==0:cell.set_text_props(weight='bold')
    text(ax,5,.95,'Stage 1 learns from the suffix after SL; Stage 3 advances the pointer.',9)
    text(ax,5,.48,'“…” denotes unused local slots; only populated SIDs count toward wire size.',9)
    save(fig,'fig2_srh_pointer_mechanism')
def discovery():
    fig,axes=plt.subplots(1,2,figsize=(7.2,3.1),gridspec_kw={'width_ratios':[1,1.15]})
    fig.subplots_adjust(left=.09,right=.97,bottom=.22,top=.82,wspace=.45)
    ax=axes[0]; ax.bar([0,1],[.25,.76375],width=.45,color=['#BBC7CF',BLUE])
    ax.axhline(.51,color=RED,ls='--',lw=1)
    ax.text(.05,.55,'θ = 0.51',transform=ax.get_yaxis_transform(),ha='left',color=RED,fontsize=9)
    ax.set(ylim=(0,1),xticks=[0,1],xticklabels=['Prior','After ACK'],ylabel='Next-hop weight')
    ax.set_title('(a) Confidence update',fontsize=10,pad=12)
    for i,v in enumerate([.25,.76375]):ax.text(i,v+.035,f'{v:.3f}',ha='center',fontsize=10)
    ax.spines[['top','right']].set_visible(False);ax.tick_params(labelsize=9)
    ax=axes[1];ax.axis('off');ax.set(xlim=(0,1),ylim=(0,1))
    ax.set_title('(b) Clone budget',fontsize=10,pad=12)
    levels=[([.5],.92),([.27,.73],.53),([.13,.39,.61,.87],.13)]
    for (xs,y),(nxs,ny) in zip(levels,levels[1:]):
        for i,nx in enumerate(nxs):arrow(ax,(xs[i//2],y-.06),(nx,ny+.06),INK)
    for budget,(xs,y) in zip([2,1,0],levels):
        for x in xs:ax.text(x,y,str(budget),ha='center',va='center',fontsize=10,
            bbox={'boxstyle':'circle,pad=.3','fc':'white','ec':BLUE,'lw':1})
    fig.text(.30,.055,'Example: four neighbors, α(2) = 0.685',ha='center',fontsize=9)
    fig.text(.77,.055,'At most four leaf branches',ha='center',fontsize=9)
    save(fig,'fig4_stage2_discovery')
def failover():
    fig,ax=canvas(3.5)
    text(ax,2.2,4.4,'(a) Local reroute',10,weight='bold')
    text(ax,7.1,4.4,'(b) Restore, then rewrite',10,weight='bold')
    node(ax,.8,2.7,'R');node(ax,3.7,3.5,'F',RED);node(ax,3.7,1.9,'V',GREEN)
    arrow(ax,(1.05,2.8),(3.4,3.45),RED,True);text(ax,2.2,3.6,'Link down',9,RED)
    arrow(ax,(1.05,2.6),(3.4,1.95),GREEN);text(ax,2.2,1.65,'Loop-free alternate',9,GREEN)
    states=[('Before attempt','SL = 14, DA = R'),('Failed attempt','SL = 13, DA = F'),
            ('Restore → retry','SL: 14 → 13, DA = V')]
    for y,(title,detail) in zip([3.5,2.5,1.5],states):
        text(ax,7.1,y+.15,title,10,weight='bold');text(ax,7.1,y-.2,detail,10)
    arrow(ax,(7.1,3.02),(7.1,2.91),INK);arrow(ax,(7.1,2.02),(7.1,1.91),INK)
    text(ax,5,.55,'Remove failed neighbor; renormalize. Idle weights age toward uniform (τ = 8 s).',9)
    save(fig,'fig5_stage4_failover')
if __name__=='__main__':
    scenario();mechanism();discovery();failover()
    print('Generated four schematics as vector PDF / SVG and PNG fallbacks.')
