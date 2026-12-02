package zeksi.cubeform;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import com.mojang.math.Axis;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.client.renderer.MultiBufferSource;
import net.minecraft.client.renderer.RenderType;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.client.resources.PlayerSkin;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;

import java.util.List;

/** Renders one batched mesh per texture; the voxels are persistent across all three forms. */
public final class VoxelRenderer {
    private static final ResourceLocation MATERIAL = ResourceLocation.fromNamespaceAndPath("minecraft","textures/block/white_concrete.png");
    private VoxelRenderer(){}
    private static final int[][] FACE = {{0,3,2,1},{4,5,6,7},{0,4,7,3},{1,2,6,5},{0,1,5,4},{3,7,6,2}};
    private static final int[][] NORMAL = {{0,0,-1},{0,0,1},{-1,0,0},{1,0,0},{0,-1,0},{0,1,0}};
    private static final int[][] CORNER = {{-1,-1,-1},{1,-1,-1},{1,1,-1},{-1,1,-1},{-1,-1,1},{1,-1,1},{1,1,1},{-1,1,1}};

    public static void render(AbstractClientPlayer p, float partial, PoseStack pose, MultiBufferSource buffers, int light){
        PlayerSkin skin=p.getSkin();
        List<VoxelLayout.Voxel> voxels=skin.model()==PlayerSkin.Model.SLIM?VoxelLayout.SLIM:VoxelLayout.REGULAR;
        float wp=CubeFormClient.weight(CubeFormClient.PLAYER,partial), wb=CubeFormClient.weight(CubeFormClient.BLOCK,partial), wh=CubeFormClient.weight(CubeFormClient.BOAT,partial);
        float t=p.tickCount+partial, mix=1-Math.max(wp,Math.max(wb,wh));
        float bodyYaw=Mth.rotLerp(partial,p.yBodyRotO,p.yBodyRot);
        float headYaw=Mth.clamp(Mth.wrapDegrees(Mth.rotLerp(partial,p.yHeadRotO,p.yHeadRot)-bodyYaw),-85,85);
        float pitch=p.getXRot();
        float step=p.walkAnimation.position(partial)*.6662f, speed=Math.min(1,p.walkAnimation.speed(partial));
        float swing=(float)Math.cos(step)*speed*.8f;
        int helmet=color(p.getItemBySlot(EquipmentSlot.HEAD)), chest=color(p.getItemBySlot(EquipmentSlot.CHEST)),
            legs=color(p.getItemBySlot(EquipmentSlot.LEGS)), boots=color(p.getItemBySlot(EquipmentSlot.FEET));
        int[] colors={helmet,chest,chest,chest,legs,legs};
        pose.pushPose();
        try{
            pose.mulPose(Axis.YP.rotationDegrees(-bodyYaw));
            // Exactly two texture batches. Avoid switching buffers for each voxel.
            for(int pass=0;pass<2;pass++){
                VertexConsumer vc=buffers.getBuffer(RenderType.entityCutoutNoCull(pass==0?skin.texture():MATERIAL));
                PoseStack.Pose matrix=pose.last();
                for(VoxelLayout.Voxel v:voxels){
                    int material=colors[v.part()];
                    if((v.part()==VoxelLayout.RIGHT_LEG||v.part()==VoxelLayout.LEFT_LEG)&&v.local().y()<.25f&&boots!=0)material=boots;
                    boolean colored=material!=0 || wb>.75f;
                    if(colored!=(pass==1))continue;
                    float x=v.local().x(), y=v.local().y(), z=v.local().z();
                    float ang=switch(v.part()){
                        case VoxelLayout.RIGHT_ARM,VoxelLayout.LEFT_LEG->-swing;
                        case VoxelLayout.LEFT_ARM,VoxelLayout.RIGHT_LEG->swing;
                        case VoxelLayout.HEAD->pitch*Mth.DEG_TO_RAD;
                        default->0;
                    };
                    float dy=y-v.pivot().y(), dz=z-v.pivot().z();
                    y=v.pivot().y()+dy*(float)Math.cos(ang)-dz*(float)Math.sin(ang);
                    z=v.pivot().z()+dy*(float)Math.sin(ang)+dz*(float)Math.cos(ang);
                    if(v.part()==VoxelLayout.HEAD){
                        float a=-headYaw*Mth.DEG_TO_RAD, dx=x-v.pivot().x(); dz=z-v.pivot().z();
                        x=v.pivot().x()+dx*(float)Math.cos(a)+dz*(float)Math.sin(a);
                        z=v.pivot().z()-dx*(float)Math.sin(a)+dz*(float)Math.cos(a);
                    }
                    // Deterministic airborne arc plus slight idle shimmer. No random respawning or scale-to-zero.
                    float scatter=mix*.35f, phase=v.phase();
                    x=x*wp+v.block().x()*wb+v.boat().x()*wh+(float)Math.cos(phase+t*.18f)*scatter;
                    y=y*wp+v.block().y()*wb+(v.boat().y()+(float)Math.sin(t*.14f)*.025f)*wh
                        +(float)Math.sin(phase+t*.19f)*(.008f+scatter*.8f)+mix*.13f;
                    z=z*wp+v.block().z()*wb+v.boat().z()*wh+(float)Math.sin(phase+t*.16f)*scatter;
                    float half=.029f+mix*.004f;
                    int rgb=colored?(wb>.75f?blend(material==0?CubeFormClient.blockColor():material,CubeFormClient.blockColor(),(wb-.75f)*4):material):0xffffff;
                    float shade=.80f+.20f*(float)(.5+.5*Math.sin(phase*9.1));
                    cube(vc,matrix,x,y,z,half,pass==0?v.u():.5f,pass==0?v.v():.5f,rgb,shade,light);
                }
            }
        }finally{pose.popPose();}
    }
    private static int color(ItemStack stack){
        if(stack.isEmpty())return 0;
        String id=BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath();
        if(id.startsWith("golden_"))return 0xffcc35;
        if(id.startsWith("diamond_"))return 0x47e7d9;
        if(id.startsWith("netherite_"))return 0x504453;
        if(id.startsWith("iron_"))return 0xd2d4d4;
        if(id.startsWith("chainmail_"))return 0x8a919c;
        if(id.startsWith("leather_"))return 0x9c633f;
        if(id.equals("turtle_helmet"))return 0x4c9b45;
        return 0;
    }
    private static int blend(int a,int b,float t){
        t=Math.max(0,Math.min(1,t));
        return ((int)Mth.lerp(t,(a>>16)&255,(b>>16)&255)<<16)
             | ((int)Mth.lerp(t,(a>>8)&255,(b>>8)&255)<<8)
             | (int)Mth.lerp(t,a&255,b&255);
    }
    private static void cube(VertexConsumer vc,PoseStack.Pose pose,float x,float y,float z,float r,float u,float v,int rgb,float shade,int light){
        int red=(int)(((rgb>>16)&255)*shade), green=(int)(((rgb>>8)&255)*shade), blue=(int)((rgb&255)*shade);
        for(int f=0;f<6;f++)for(int index:FACE[f]){
            int[] c=CORNER[index], n=NORMAL[f];
            vc.addVertex(pose,x+c[0]*r,y+c[1]*r,z+c[2]*r)
                .setColor(red,green,blue,255).setUv(u,v).setOverlay(OverlayTexture.NO_OVERLAY).setLight(light)
                .setNormal(pose,n[0],n[1],n[2]);
        }
    }
}
