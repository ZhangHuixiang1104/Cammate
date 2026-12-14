package com.liveaicapture.mvp.ui.theme
import androidx.compose.material3.Typography
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

// Use the same readable system family on native screens and the Agent workspace.
val Typography = Typography(
    headlineLarge = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.SemiBold, fontSize=30.sp, lineHeight=40.sp),
    headlineMedium = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.SemiBold, fontSize=26.sp, lineHeight=36.sp),
    headlineSmall = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.SemiBold, fontSize=23.sp, lineHeight=32.sp),
    titleLarge = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.SemiBold, fontSize=22.sp, lineHeight=30.sp),
    titleMedium = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Medium, fontSize=18.sp, lineHeight=26.sp),
    titleSmall = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Medium, fontSize=16.sp, lineHeight=24.sp),
    bodyLarge = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Normal, fontSize=16.sp, lineHeight=25.sp),
    bodyMedium = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Normal, fontSize=15.sp, lineHeight=23.sp),
    bodySmall = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Normal, fontSize=13.sp, lineHeight=20.sp),
    labelLarge = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Medium, fontSize=14.sp, lineHeight=21.sp),
    labelMedium = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Medium, fontSize=12.sp, lineHeight=18.sp),
    labelSmall = TextStyle(fontFamily=FontFamily.SansSerif, fontWeight=FontWeight.Medium, fontSize=11.sp, lineHeight=16.sp),
)
