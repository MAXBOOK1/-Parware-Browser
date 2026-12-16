#pragma once
#include <windows.h>

// All calls and callbacks must occur on the Qt GUI (STA) thread. Strings passed
// to callbacks are borrowed and valid only for the duration of the callback.
extern "C" {
typedef void (__cdecl *ParwareCallback)(void* context, int event, const wchar_t* text, int value);
// Events: 1 ready; 2 source changed; 3 navigation completed (value=success);
// 4 initialization error (value=HRESULT); 5 history state
// (value bit 0=back, bit 1=forward); 6 navigation started (text=id);
// 3 navigation completed (text=id, value=success); 7 title changed;
// 8 navigation error (text=id, value=WebErrorStatus); 9 process failure (value=kind);
// 10 website-data clear completion (value=HRESULT); 11 download started;
// 12 permission request (text=kind, gesture, URI separated by newlines; value=id);
// 13 permission request canceled (value=id); 14 audio state (bits: playing=1, muted=2);
// 15 media-script JSON result (value=request id); 16 new-window request (text=URL);
// 17 download snapshot (value=tab-local operation ID, text=state, reason,
// received, total, can-resume, URI, result path separated by newlines).
__declspec(dllexport) HRESULT __cdecl pw_initialize();
__declspec(dllexport) HRESULT __cdecl pw_create(HWND parent, const wchar_t* profile, ParwareCallback callback, void* context, void** result);
__declspec(dllexport) void __cdecl pw_destroy(void* handle);
__declspec(dllexport) HRESULT __cdecl pw_resize(void* handle, int width, int height);
__declspec(dllexport) HRESULT __cdecl pw_navigate(void* handle, const wchar_t* url);
__declspec(dllexport) HRESULT __cdecl pw_back(void* handle);
__declspec(dllexport) HRESULT __cdecl pw_forward(void* handle);
__declspec(dllexport) HRESULT __cdecl pw_reload(void* handle);
__declspec(dllexport) HRESULT __cdecl pw_stop(void* handle);
// Acts on a tracked operation: 1 pause, 2 resume when supported, 3 cancel.
__declspec(dllexport) HRESULT __cdecl pw_download_action(void* handle, int id, int action);
// Release event handlers and operation only after confirmed completion/cancel.
__declspec(dllexport) HRESULT __cdecl pw_download_release(void* handle, int id);
// Opens WebView2's own download dialog (requires ICoreWebView2_9).
__declspec(dllexport) HRESULT __cdecl pw_open_downloads(void* handle);
__declspec(dllexport) HRESULT __cdecl pw_media_script(void* handle, int request_id, const wchar_t* script);
__declspec(dllexport) HRESULT __cdecl pw_set_audio_muted(void* handle, int muted);
__declspec(dllexport) HRESULT __cdecl pw_permission_response(void* handle, int id, int allow);
// kind: 1 cookies, 2 disk cache, 3 all site data. Completion via event 10.
__declspec(dllexport) HRESULT __cdecl pw_clear_website_data(void* handle, int kind);
}
