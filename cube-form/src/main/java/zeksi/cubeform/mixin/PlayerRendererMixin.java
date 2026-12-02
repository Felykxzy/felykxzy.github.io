package zeksi.cubeform.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.client.renderer.MultiBufferSource;
import net.minecraft.client.renderer.entity.player.PlayerRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import zeksi.cubeform.CubeFormClient;
import zeksi.cubeform.VoxelRenderer;

@Mixin(PlayerRenderer.class)
public class PlayerRendererMixin {
    @Inject(method = "render(Lnet/minecraft/client/player/AbstractClientPlayer;FFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/MultiBufferSource;I)V", at = @At("HEAD"), cancellable = true)
    private void cubeform$render(AbstractClientPlayer player, float yaw, float partial, PoseStack pose, MultiBufferSource buf, int light, CallbackInfo ci) {
        Minecraft mc=Minecraft.getInstance();
        if(!CubeFormClient.enabled || player!=mc.player || player.isInvisible() || player.isSpectator()
            || player.isSleeping() || player.isPassenger() || player.isFallFlying() || !player.isAlive())return;
        VoxelRenderer.render(player,partial,pose,buf,light);
        ci.cancel();
    }
}
