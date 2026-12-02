package zeksi.cubeform;

import java.util.ArrayList;
import java.util.List;

/** Immutable CPU geometry shared by all renders; no Minecraft or GL dependencies. */
public final class VoxelLayout {
    public static final int HEAD=0, BODY=1, RIGHT_ARM=2, LEFT_ARM=3, RIGHT_LEG=4, LEFT_LEG=5;
    public record Point(float x, float y, float z) {}
    public record Voxel(int part, Point local, Point pivot, float u, float v, Point block, Point boat, float phase) {}
    private record Seed(int part, Point local, Point pivot, float u, float v) {}
    public static final List<Voxel> REGULAR = build(false);
    public static final List<Voxel> SLIM = build(true);
    private VoxelLayout() {}

    private static List<Voxel> build(boolean slim) {
        List<Seed> seeds = new ArrayList<>();
        box(seeds, HEAD, 8,8,8, 0,24,0, 0,0, 0,24,0);
        box(seeds, BODY, 8,12,4, 0,12,0, 16,16, 0,12,0);
        int w = slim ? 3 : 4;
        box(seeds, RIGHT_ARM,w,12,4, -(4+w/2f),12,0, 40,16, -(4+w/2f),22,0);
        box(seeds, LEFT_ARM,w,12,4, 4+w/2f,12,0, 32,48, 4+w/2f,22,0);
        box(seeds, RIGHT_LEG,4,12,4, -2,0,0, 0,16, -2,12,0);
        box(seeds, LEFT_LEG,4,12,4, 2,0,0, 16,48, 2,12,0);
        List<Point> block = new ArrayList<>(), boat = new ArrayList<>();
        int n=16;
        for(int y=0;y<n;y++) for(int x=0;x<n;x++) for(int z=0;z<n;z++)
            if(x==0||x==n-1||y==0||y==n-1||z==0||z==n-1)
                block.add(new Point((x-7.5f)/16, (y+0.5f)/16, (z-7.5f)/16));
        // Open hull, wide floor, rounded bow/stern, raised gunwales.
        for(int z=0;z<30;z++) {
            int half = Math.min(10, 5+Math.min(z,29-z));
            for(int x=-half;x<=half;x++) boat.add(new Point(x*.064f, .10f, (z-14.5f)*.064f));
            for(int y=1;y<=7;y++) {
                float xx = (half + y*.18f)*.064f;
                float yy = .10f+y*.052f;
                boat.add(new Point(-xx,yy,(z-14.5f)*.064f));
                boat.add(new Point(xx,yy,(z-14.5f)*.064f));
                if(z==0||z==29) for(int x=-half+1;x<half;x++)
                    boat.add(new Point(x*.064f,yy,(z-14.5f)*.064f));
            }
        }
        // Small paddle blades, attached visually; no entity or physics is created.
        for(int side : new int[]{-1,1}) for(int z=0;z<8;z++) for(int y=0;y<3;y++)
            boat.add(new Point(side*(.78f+z*.022f), .22f-y*.055f, -.15f-z*.066f));
        List<Voxel> out=new ArrayList<>(seeds.size());
        for(int i=0;i<seeds.size();i++){
            Seed s=seeds.get(i);
            // Multiplicative permutation distributes the original body colors across the new shell.
            int order=(i*37)%seeds.size();
            // 37 may share a factor with count: use direct ordering if that occurs.
            if(seeds.size()%37==0) order=i;
            Point b=block.get(order*block.size()/seeds.size());
            Point h=boat.get(order*boat.size()/seeds.size());
            out.add(new Voxel(s.part,s.local,s.pivot,s.u,s.v,b,h,(i*2.3999632f)%6.2831853f));
        }
        return List.copyOf(out);
    }

    private static void box(List<Seed> out,int part,int w,int h,int d,float cx,float base,float cz,int u,int v,float px,float py,float pz){
        Point pivot=new Point(px/16,py/16,pz/16);
        for(int y=0;y<h;y++)for(int x=0;x<w;x++)for(int z=0;z<d;z++){
            if(x!=0&&x!=w-1&&y!=0&&y!=h-1&&z!=0&&z!=d-1)continue;
            int row=h-1-y, tx,ty;
            // Vanilla skin cuboid unwrap; sample pixel centers, rather than stretch the entire texture.
            if(z==d-1){tx=u+d+x;ty=v+d+row;}
            else if(z==0){tx=u+d+w+d+(w-1-x);ty=v+d+row;}
            else if(x==0){tx=u+z;ty=v+d+row;}
            else if(x==w-1){tx=u+d+w+(d-1-z);ty=v+d+row;}
            else if(y==h-1){tx=u+d+x;ty=v+z;}
            else {tx=u+d+w+x;ty=v+(d-1-z);}
            Point p=new Point((cx+x-(w-1)*.5f)/16,(base+y+.5f)/16,(cz+z-(d-1)*.5f)/16);
            out.add(new Seed(part,p,pivot,(tx+.5f)/64,(ty+.5f)/64));
        }
    }
}
