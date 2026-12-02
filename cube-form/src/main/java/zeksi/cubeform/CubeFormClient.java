package zeksi.cubeform;

import com.mojang.blaze3d.platform.InputConstants;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandManager;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandRegistrationCallback;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.keybinding.v1.KeyBindingHelper;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import org.lwjgl.glfw.GLFW;

/** Client-only particle morph. The real player, collision box and movement are unchanged. */
public final class CubeFormClient implements ClientModInitializer {
    public static final int PLAYER = 0, BLOCK = 1, BOAT = 2;
    public static boolean enabled = true;
    private static final float[] weights = {1, 0, 0}, previous = {1, 0, 0};
    private static int manual = -1, still = 0, lastTarget = PLAYER;
    private static BlockState shape = Blocks.GRASS_BLOCK.defaultBlockState();
    private static Object lastPlayer, lastLevel;
    private static KeyMapping key;

    public static int blockColor() {
        int rgb = shape.getBlock().defaultMapColor().col;
        return rgb == 0 ? 0x8BA15D : rgb;
    }
    public static float weight(int form, float partial) {
        return previous[form] + (weights[form] - previous[form]) * Math.max(0, Math.min(1, partial));
    }

    @Override public void onInitializeClient() {
        key = KeyBindingHelper.registerKeyBinding(new KeyMapping("key.cubeform.toggle", InputConstants.Type.KEYSYM, GLFW.GLFW_KEY_V, "key.categories.misc"));
        ClientCommandRegistrationCallback.EVENT.register((d, r) -> d.register(ClientCommandManager.literal("cube")
            .executes(c -> { toggle(); return 1; })
            .then(ClientCommandManager.literal("auto").executes(c -> setMode(-1)))
            .then(ClientCommandManager.literal("player").executes(c -> setMode(PLAYER)))
            .then(ClientCommandManager.literal("block").executes(c -> setMode(BLOCK)))
            .then(ClientCommandManager.literal("boat").executes(c -> setMode(BOAT)))));
        ClientTickEvents.END_CLIENT_TICK.register(mc -> {
            while (key.consumeClick()) toggle();
            tick(mc);
        });
    }

    private static void reset() {
        weights[0] = previous[0] = 1;
        weights[1] = previous[1] = weights[2] = previous[2] = 0;
        still = 0;
        lastTarget = PLAYER;
    }
    private static int setMode(int mode) {
        enabled = true;
        manual = mode;
        still = 0;
        Minecraft mc = Minecraft.getInstance();
        if (mc.player != null) mc.player.displayClientMessage(Component.literal("Cube Form: " + switch (mode) {
            case PLAYER -> "player"; case BLOCK -> "block"; case BOAT -> "boat"; default -> "auto";
        }), true);
        return 1;
    }
    public static void toggle() {
        Minecraft mc = Minecraft.getInstance();
        enabled = !enabled;
        manual = -1;
        reset();
        if (mc.player != null) mc.player.displayClientMessage(Component.literal(enabled ? "Cube Form: ON" : "Cube Form: OFF"), true);
    }
    private static boolean fullBlock(Minecraft mc, BlockPos p) {
        BlockState st = mc.level.getBlockState(p);
        return !st.isAir() && st.isCollisionShapeFullBlock(mc.level, p);
    }
    private static BlockState pickBlock(Minecraft mc) {
        if (mc.hitResult instanceof BlockHitResult br && br.getType() == HitResult.Type.BLOCK
            && mc.player.getEyePosition().distanceTo(br.getLocation()) <= 5.0 && fullBlock(mc, br.getBlockPos())) {
            return mc.level.getBlockState(br.getBlockPos());
        }
        BlockPos below = BlockPos.containing(mc.player.getX(), mc.player.getY() - 0.5, mc.player.getZ());
        return fullBlock(mc, below) ? mc.level.getBlockState(below) : Blocks.GRASS_BLOCK.defaultBlockState();
    }
    private static void tick(Minecraft mc) {
        if (mc.player == null || mc.level == null || lastPlayer != mc.player || lastLevel != mc.level) {
            lastPlayer = mc.player; lastLevel = mc.level;
            reset();
            if (mc.player == null || mc.level == null) return;
        }
        if (!enabled) return;
        int target = PLAYER;
        if (manual >= 0) target = manual;
        else if (mc.player.isPassenger() || mc.player.isSleeping() || mc.player.isFallFlying() || mc.player.isSpectator()) still = 0;
        else if (mc.player.isInWater()) { target = BOAT; still = 0; }
        else {
            double dx = mc.player.getX() - mc.player.xo, dz = mc.player.getZ() - mc.player.zo;
            boolean moving = dx * dx + dz * dz > 0.0004;
            if (moving || !mc.player.onGround()) still = 0;
            else if (++still >= 20) { still = 20; target = BLOCK; }
        }
        if (target == BLOCK && lastTarget != BLOCK) shape = pickBlock(mc);
        lastTarget = target;
        // All three weights are continuous, even if a transition is interrupted.
        for (int i = 0; i < 3; i++) {
            previous[i] = weights[i];
            weights[i] += ((i == target ? 1f : 0f) - weights[i]) * 0.25f;
        }
    }
}
