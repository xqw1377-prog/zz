package com.zhenzhen.framing

/**
 * 拍摄结果的旋转处理（纯逻辑，无 Android 依赖）。
 *
 * 只按 CameraX 给出的 [androidx.camera.core.ImageInfo.getRotationDegrees] 旋转一次；
 * 不解析也不叠加 EXIF 方向，避免重复旋转。
 * 旋转只做 0 / 90 / 180 / 270 的整像素换位，不裁切、不缩放、不改色，原始图像内容不被篡改。
 */
object CaptureRotation {

    private val SUPPORTED_DEGREES = setOf(0, 90, 180, 270)

    /** 归一化旋转角度；不支持的取值一律按 0 处理（不旋转）。 */
    fun normalizedDegrees(degrees: Int): Int = if (degrees in SUPPORTED_DEGREES) degrees else 0

    /** 是否需要旋转。 */
    fun requiresRotation(degrees: Int): Boolean = normalizedDegrees(degrees) != 0

    /** 旋转后的宽高（90 / 270 互换）。 */
    fun rotatedSize(width: Int, height: Int, degrees: Int): Pair<Int, Int> {
        return when (normalizedDegrees(degrees)) {
            90, 270 -> height to width
            else -> width to height
        }
    }
}
