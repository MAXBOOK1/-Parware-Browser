"""Translations for application chrome (web pages are not translated)."""
AR = {
    "Back": "رجوع", "Forward": "تقدم", "Reload": "إعادة التحميل", "Home": "الرئيسية",
    "Bookmark current page": "إضافة الصفحة للمفضلة", "Manage bookmarks": "إدارة المفضلة",
    "Browsing history": "سجل التصفح", "New tab": "علامة تبويب جديدة", "Bookmarks": "المفضلة", "History": "السجل",
    "Search or enter a web address": "ابحث أو أدخل عنوان ويب", "Address and search": "العنوان والبحث",
    "Customize": "تخصيص", "Appearance and layout": "المظهر والتخطيط", "Changes are saved immediately.": "تُحفظ التغييرات فورًا.",
    "Theme": "السمة", "Dark": "داكنة", "Light": "فاتحة", "Accent color": "لون التمييز", "Choose color…": "اختيار لون…",
    "Language": "اللغة", "English": "الإنجليزية", "Arabic": "العربية", "Toolbar position": "موضع شريط الأدوات",
    "Top": "أعلى", "Bottom": "أسفل", "Tab position": "موضع علامات التبويب", "Tab style": "نمط علامات التبويب",
    "Rounded": "مستدير", "Square": "مربع", "Interface density": "كثافة الواجهة", "Compact": "مضغوطة",
    "Comfortable": "مريحة", "Spacious": "واسعة", "Font size": "حجم الخط", "Toolbar buttons": "أزرار شريط الأدوات",
    "Tabs": "علامات التبويب", "Cancel": "إلغاء",
    "Close": "إغلاق", "Open": "فتح", "Add": "إضافة", "Edit": "تعديل", "Delete": "حذف",
    "Library error": "خطأ في المكتبة", "Bookmark": "إشارة مرجعية", "Name:": "الاسم:",
    "HTTP or HTTPS URL:": "عنوان HTTP أو HTTPS:", "Delete bookmark": "حذف الإشارة المرجعية",
    "Delete ‘{title}’?": "هل تريد حذف «{title}»؟", "Bookmark added": "أُضيفت الإشارة المرجعية",
    "Could not add bookmark: {error}": "تعذرت إضافة الإشارة المرجعية: {error}",
    "Starting WebView2…": "جارٍ بدء WebView2…", "Ready": "جاهز", "Loading…": "جارٍ التحميل…", "Page loaded": "اكتمل تحميل الصفحة",
    "Navigation failed (error details unavailable).": "فشل التنقل (تفاصيل الخطأ غير متاحة).",
    "Settings error": "خطأ في الإعدادات", "Preferences could not be saved: {error}": "تعذر حفظ التفضيلات: {error}",
    "Preferences could not be loaded: {error}": "تعذر تحميل التفضيلات: {error}",
    "Browser is not ready to navigate.": "المتصفح غير جاهز للتنقل.",
    "No writable application data location is available.": "لا يتوفر موقع قابل للكتابة لبيانات التطبيق.",
    "Reset to defaults": "استعادة الإعدادات الافتراضية", "Saved": "تم الحفظ",
}


def tr(language, text, **kwargs):
    value = AR.get(text, text) if language == "ar" else text
    return value.format(**kwargs) if kwargs else value
