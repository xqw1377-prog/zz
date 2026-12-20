package com.zhenzhen.framing

import kotlin.math.max

/**
 * 分析帧几何信息。
 *
 * @param frameWidth 分析帧缓冲区宽度（未旋转）
 * @param frameHeight 分析帧缓冲区高度（未旋转）
 * @param rotationDegrees 缓冲区旋转到竖屏正向所需角度，仅支持 0 / 90 / 180 / 270
 * @param viewWidth 预览可见区域宽度（px）
 * @param viewHeight 预览可见区域高度（px）
 */
data class FrameGeometry(
    val frameWidth: Int,
    val frameHeight: Int,
    val rotationDegrees: Int,
    val viewWidth: Int,
    val viewHeight: Int,
)

/** 人脸框，坐标为分析帧缓冲区像素坐标（未旋转）。 */
data class FaceBox(val left: Float, val top: Float, val right: Float, val bottom: Float) {
    val centerX: Float get() = (left + right) / 2f
    val centerY: Float get() = (top + bottom) / 2f
}

/**
 * 把分析帧中的人脸位置映射到「预览可见区域」的归一化坐标。
 *
 * 归一化坐标：0 = 预览左边缘，1 = 预览右边缘；纵向同理。
 * 预览按 FILL_CENTER 显示：等比缩放后居中裁切，因此与帧宽高比不同的预览会裁掉一部分。
 *
 * 本类不含任何 Android 依赖，可直接在 JVM 单元测试中验证。
 */
object PreviewMapper {

    private val SUPPORTED_ROTATIONS = setOf(0, 90, 180, 270)

    /** 旋转后的正向宽高；几何非法时返回 null。 */
    fun uprightSize(geometry: FrameGeometry): Pair<Int, Int>? {
        if (!isValid(geometry)) return null
        return when (geometry.rotationDegrees) {
            90, 270 -> geometry.frameHeight to geometry.frameWidth
            else -> geometry.frameWidth to geometry.frameHeight
        }
    }

    /** 把缓冲区坐标旋转到正向坐标；几何非法时返回 null。 */
    fun toUpright(geometry: FrameGeometry, x: Float, y: Float): Pair<Float, Float>? {
        if (!isValid(geometry)) return null
        val w = geometry.frameWidth.toFloat()
        val h = geometry.frameHeight.toFloat()
        return when (geometry.rotationDegrees) {
            90 -> (h - y) to x
            180 -> (w - x) to (h - y)
            270 -> y to (w - x)
            else -> x to y
        }
    }

    /**
     * 人脸横向中心在预览可见区域中的归一化位置。
     * 几何非法或人脸框非法时返回 null，由上层按异常处理并清空指引。
     */
    fun toPreviewNormalizedX(geometry: FrameGeometry, box: FaceBox): Double? {
        val (uprightW, uprightH) = uprightSize(geometry) ?: return null
        val upright = toUpright(geometry, box.centerX, box.centerY) ?: return null
        val ux = upright.first
        if (!ux.isFinite()) return null

        val viewW = geometry.viewWidth.toDouble()
        val viewH = geometry.viewHeight.toDouble()
        val scale = max(viewW / uprightW.toDouble(), viewH / uprightH.toDouble())
        val scaledW = uprightW * scale
        val offsetX = (scaledW - viewW) / 2.0
        val normalized = (ux * scale - offsetX) / viewW
        return if (normalized.isFinite()) normalized else null
    }

    private fun isValid(geometry: FrameGeometry): Boolean {
        return geometry.frameWidth > 0 &&
            geometry.frameHeight > 0 &&
            geometry.viewWidth > 0 &&
            geometry.viewHeight > 0 &&
            geometry.rotationDegrees in SUPPORTED_ROTATIONS
    }
}
