package com.liveaicapture.mvp.camera

import android.app.Application
import android.content.ContentValues
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.provider.MediaStore
import android.util.Base64
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Reads, normalizes and saves photos without owning UI state or request jobs. */
internal class PhotoMedia(private val application: Application) {
    fun encodePhotoUriToBase64(photoUri: String, maxSide: Int = 1600, jpegQuality: Int = 88): String {
        val app = application
        val uri = Uri.parse(photoUri)
        val resolver = app.contentResolver
        val originalBytes = resolver.openInputStream(uri)?.use { it.readBytes() }
            ?: throw IllegalStateException("无法读取原图")
        if (originalBytes.isEmpty()) {
            throw IllegalStateException("原图内容为空")
        }
        val normalized = decodeNormalizedBitmap(originalBytes, maxSide = maxSide)
        val normalizedOutput = ByteArrayOutputStream()
        normalized.compress(Bitmap.CompressFormat.JPEG, jpegQuality, normalizedOutput)
        normalized.recycle()
        val normalizedBytes = normalizedOutput.toByteArray()
        if (normalizedBytes.isEmpty()) {
            throw IllegalStateException("图片编码失败")
        }
        return Base64.encodeToString(normalizedBytes, Base64.NO_WRAP)
    }

    fun readPhotoAspectRatio(photoUri: String): Float {
        return runCatching {
            val app = application
            val uri = Uri.parse(photoUri)
            val bytes = app.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                ?: return@runCatching 3f / 4f
            readImageAspectRatio(bytes)
        }.getOrElse { 3f / 4f }
    }

    fun readBase64AspectRatio(base64Data: String, fallbackAspectRatio: () -> Float): Float {
        return runCatching {
            val bytes = Base64.decode(base64Data, Base64.DEFAULT)
            readImageAspectRatio(bytes)
        }.getOrElse { fallbackAspectRatio() }
    }

    private fun readImageAspectRatio(imageBytes: ByteArray): Float {
        if (imageBytes.isEmpty()) return 3f / 4f
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(imageBytes, 0, imageBytes.size, bounds)
        val width = bounds.outWidth.coerceAtLeast(1)
        val height = bounds.outHeight.coerceAtLeast(1)
        val orientation = readExifOrientation(imageBytes)
        val swap = orientation in setOf(
            ExifInterface.ORIENTATION_ROTATE_90,
            ExifInterface.ORIENTATION_ROTATE_270,
            ExifInterface.ORIENTATION_TRANSPOSE,
            ExifInterface.ORIENTATION_TRANSVERSE,
        )
        val finalWidth = if (swap) height else width
        val finalHeight = if (swap) width else height
        return finalWidth.toFloat() / finalHeight.toFloat()
    }

    private fun decodeNormalizedBitmap(imageBytes: ByteArray, maxSide: Int): Bitmap {
        val source = BitmapFactory.decodeByteArray(imageBytes, 0, imageBytes.size)
            ?: throw IllegalStateException("failed to decode selected image")
        val oriented = applyExifOrientation(source, readExifOrientation(imageBytes))
        val longestSide = maxOf(oriented.width, oriented.height).coerceAtLeast(1)
        if (longestSide <= maxSide) {
            return oriented
        }
        val scale = maxSide.toFloat() / longestSide.toFloat()
        val scaled = Bitmap.createScaledBitmap(
            oriented,
            (oriented.width * scale).toInt().coerceAtLeast(1),
            (oriented.height * scale).toInt().coerceAtLeast(1),
            true,
        )
        if (scaled !== oriented) {
            oriented.recycle()
        }
        return scaled
    }

    private fun readExifOrientation(imageBytes: ByteArray): Int {
        return runCatching {
            ExifInterface(ByteArrayInputStream(imageBytes)).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)
    }

    private fun applyExifOrientation(bitmap: Bitmap, orientation: Int): Bitmap {
        val matrix = Matrix()
        when (orientation) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> matrix.setScale(-1f, 1f)
            ExifInterface.ORIENTATION_ROTATE_180 -> matrix.setRotate(180f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> {
                matrix.setRotate(180f)
                matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_TRANSPOSE -> {
                matrix.setRotate(90f)
                matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_ROTATE_90 -> matrix.setRotate(90f)
            ExifInterface.ORIENTATION_TRANSVERSE -> {
                matrix.setRotate(-90f)
                matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_ROTATE_270 -> matrix.setRotate(-90f)
            else -> return bitmap
        }
        val transformed = Bitmap.createBitmap(
            bitmap,
            0,
            0,
            bitmap.width,
            bitmap.height,
            matrix,
            true,
        )
        if (transformed !== bitmap) {
            bitmap.recycle()
        }
        return transformed
    }

    fun saveBase64ToGallery(base64Data: String, prefix: String): String? {
        val bytes = Base64.decode(base64Data, Base64.DEFAULT)
        if (bytes.isEmpty()) return null

        val app = application
        val fileName = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())

        val contentValues = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, "${prefix}_$fileName")
            put(MediaStore.MediaColumns.MIME_TYPE, "image/jpeg")
            put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/CamMate")
        }

        val resolver = app.contentResolver
        val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, contentValues) ?: return null
        resolver.openOutputStream(uri)?.use { out -> out.write(bytes) } ?: return null
        return uri.toString()
    }
}
