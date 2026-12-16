#if !defined(_M_X64)
#error Parware WebView2 bridge requires an x64 MSVC target.
#endif

#include "webview_bridge.h"
#include <WebView2.h>
#include <wrl.h>
#include <memory>
#include <new>
#include <string>

using Microsoft::WRL::Callback;
using Microsoft::WRL::ComPtr;

namespace {
struct View {
    HWND child = nullptr;
    ParwareCallback callback = nullptr;
    void* context = nullptr;
    bool closed = false;
    ComPtr<ICoreWebView2Environment> environment;
    ComPtr<ICoreWebView2Controller> controller;
    ComPtr<ICoreWebView2> webview;
    ComPtr<ICoreWebView2_4> download_webview;
    EventRegistrationToken download_token{};
    bool download_registered = false;
    EventRegistrationToken source_token{}, navigation_token{}, history_token{}, starting_token{}, title_token{}, process_token{};
    bool source_registered = false, navigation_registered = false, history_registered = false;
    bool starting_registered = false, title_registered = false, process_registered = false;
    void emit(int event, const wchar_t* text = L"", int value = 0) {
        if (!closed && callback) callback(context, event, text, value);
    }
    void error(const wchar_t* text, HRESULT code) { emit(4, text, static_cast<int>(code)); }
    void history() {
        if (!webview) return;
        BOOL back = FALSE, forward = FALSE;
        webview->get_CanGoBack(&back);
        webview->get_CanGoForward(&forward);
        emit(5, L"", (back ? 1 : 0) | (forward ? 2 : 0));
    }
    void close() {
        if (closed) return;
        closed = true;
        if (download_registered && download_webview) download_webview->remove_DownloadStarting(download_token);
        download_registered = false;
        download_webview.Reset();
        if (webview) {
            if (starting_registered) webview->remove_NavigationStarting(starting_token);
            if (title_registered) webview->remove_DocumentTitleChanged(title_token);
            if (process_registered) webview->remove_ProcessFailed(process_token);
            if (source_registered) webview->remove_SourceChanged(source_token);
            if (navigation_registered) webview->remove_NavigationCompleted(navigation_token);
            if (history_registered) webview->remove_HistoryChanged(history_token);
        }
        if (controller) controller->Close();
        webview.Reset(); controller.Reset(); environment.Reset();
        if (child) DestroyWindow(child);
        child = nullptr;
    }
    ~View() { close(); }
};
using Handle = std::shared_ptr<View>;
View* get(void* handle) { return handle ? static_cast<Handle*>(handle)->get() : nullptr; }
HRESULT ready(View* view) { return view && !view->closed && view->webview ? S_OK : E_PENDING; }
void attach(const Handle& v) {
    HRESULT hr = v->webview->add_NavigationStarting(Callback<ICoreWebView2NavigationStartingEventHandler>(
        [v](ICoreWebView2*, ICoreWebView2NavigationStartingEventArgs* args) -> HRESULT {
            if (v->closed) return S_OK;
            UINT64 id = 0; args->get_NavigationId(&id);
            auto id_text = std::to_wstring(id); v->emit(6, id_text.c_str()); return S_OK;
        }).Get(), &v->starting_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to navigation start", hr); return; }
    v->starting_registered = true;
    hr = v->webview->add_DocumentTitleChanged(Callback<ICoreWebView2DocumentTitleChangedEventHandler>(
        [v](ICoreWebView2* sender, IUnknown*) -> HRESULT {
            if (v->closed) return S_OK;
            LPWSTR title = nullptr;
            if (SUCCEEDED(sender->get_DocumentTitle(&title)) && title) { v->emit(7, title); CoTaskMemFree(title); }
            return S_OK;
        }).Get(), &v->title_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to title changes", hr); return; }
    v->title_registered = true;
    hr = v->webview->add_ProcessFailed(Callback<ICoreWebView2ProcessFailedEventHandler>(
        [v](ICoreWebView2*, ICoreWebView2ProcessFailedEventArgs* args) -> HRESULT {
            if (v->closed) return S_OK;
            COREWEBVIEW2_PROCESS_FAILED_KIND kind{}; args->get_ProcessFailedKind(&kind);
            v->emit(9, L"WebView2 process failed", static_cast<int>(kind)); return S_OK;
        }).Get(), &v->process_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to process failure", hr); return; }
    v->process_registered = true;
    hr = v->webview->add_SourceChanged(Callback<ICoreWebView2SourceChangedEventHandler>(
        [v](ICoreWebView2* sender, ICoreWebView2SourceChangedEventArgs*) -> HRESULT {
            if (v->closed) return S_OK;
            LPWSTR source = nullptr;
            if (SUCCEEDED(sender->get_Source(&source)) && source) { v->emit(2, source); CoTaskMemFree(source); }
            return S_OK;
        }).Get(), &v->source_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to source changes", hr); return; }
    v->source_registered = true;
    hr = v->webview->add_NavigationCompleted(Callback<ICoreWebView2NavigationCompletedEventHandler>(
        [v](ICoreWebView2*, ICoreWebView2NavigationCompletedEventArgs* args) -> HRESULT {
            if (v->closed) return S_OK;
            BOOL success = FALSE; args->get_IsSuccess(&success);
            UINT64 id = 0; args->get_NavigationId(&id); auto id_text = std::to_wstring(id);
            if (!success) { COREWEBVIEW2_WEB_ERROR_STATUS status{}; args->get_WebErrorStatus(&status); v->emit(8, id_text.c_str(), static_cast<int>(status)); }
            v->emit(3, id_text.c_str(), success ? 1 : 0); v->history(); return S_OK;
        }).Get(), &v->navigation_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to navigation events", hr); return; }
    v->navigation_registered = true;
    hr = v->webview->add_HistoryChanged(Callback<ICoreWebView2HistoryChangedEventHandler>(
        [v](ICoreWebView2*, IUnknown*) -> HRESULT { if (!v->closed) v->history(); return S_OK; }).Get(), &v->history_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to history events", hr); return; }
    v->history_registered = true;
    // Observational only: do not suppress the WebView2 default download dialog
    // or change its destination. Older runtimes may not expose this interface.
    if (SUCCEEDED(v->webview.As(&v->download_webview))) {
        hr = v->download_webview->add_DownloadStarting(
            Callback<ICoreWebView2DownloadStartingEventHandler>(
                [v](ICoreWebView2*, ICoreWebView2DownloadStartingEventArgs*) -> HRESULT {
                    v->emit(11); return S_OK;
                }).Get(), &v->download_token);
        v->download_registered = SUCCEEDED(hr);
        if (FAILED(hr)) v->download_webview.Reset();
    }
    v->emit(1); v->history();
}
}

extern "C" HRESULT __cdecl pw_initialize() {
    // Qt's GUI thread must be STA. S_FALSE is success if already initialized.
    return CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
}
extern "C" HRESULT __cdecl pw_create(HWND parent, const wchar_t* profile, ParwareCallback callback, void* context, void** result) {
    if (!parent || !profile || !callback || !result) return E_INVALIDARG;
    *result = nullptr;
    try {
        auto v = std::make_shared<View>();
        v->callback = callback; v->context = context;
        RECT rect{}; GetClientRect(parent, &rect);
        v->child = CreateWindowExW(0, L"STATIC", L"", WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN,
                                   0, 0, rect.right, rect.bottom, parent, nullptr, GetModuleHandleW(nullptr), nullptr);
        if (!v->child) return HRESULT_FROM_WIN32(GetLastError());
        auto handle = std::make_unique<Handle>(v);
        HRESULT hr = CreateCoreWebView2EnvironmentWithOptions(nullptr, profile, nullptr,
            Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
                [v](HRESULT result, ICoreWebView2Environment* environment) -> HRESULT {
                    if (v->closed) return S_OK;
                    if (FAILED(result) || !environment) { v->error(L"WebView2 environment initialization failed", FAILED(result) ? result : E_FAIL); return S_OK; }
                    v->environment = environment;
                    HRESULT hr = environment->CreateCoreWebView2Controller(v->child,
                        Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
                            [v](HRESULT result, ICoreWebView2Controller* controller) -> HRESULT {
                                if (v->closed) { if (controller) controller->Close(); return S_OK; }
                                if (FAILED(result) || !controller) { v->error(L"WebView2 controller initialization failed", FAILED(result) ? result : E_FAIL); return S_OK; }
                                v->controller = controller;
                                HRESULT hr = controller->get_CoreWebView2(&v->webview);
                                if (FAILED(hr) || !v->webview) { v->error(L"Could not obtain WebView2", FAILED(hr) ? hr : E_FAIL); return S_OK; }
                                RECT bounds{}; GetClientRect(v->child, &bounds); controller->put_Bounds(bounds);
                                attach(v); return S_OK;
                            }).Get());
                    if (FAILED(hr)) v->error(L"Could not start WebView2 controller", hr);
                    return S_OK;
                }).Get());
        if (FAILED(hr)) return hr;
        *result = handle.release(); return S_OK;
    } catch (const std::bad_alloc&) { return E_OUTOFMEMORY; }
}
extern "C" void __cdecl pw_destroy(void* handle) { if (handle) { auto h = static_cast<Handle*>(handle); (*h)->close(); delete h; } }
extern "C" HRESULT __cdecl pw_resize(void* handle, int width, int height) {
    auto v = get(handle); if (!v || v->closed || width < 0 || height < 0) return E_INVALIDARG;
    if (!SetWindowPos(v->child, nullptr, 0, 0, width, height, SWP_NOZORDER | SWP_NOACTIVATE)) return HRESULT_FROM_WIN32(GetLastError());
    if (v->controller) { RECT rect{0, 0, width, height}; return v->controller->put_Bounds(rect); } return S_OK;
}
extern "C" HRESULT __cdecl pw_navigate(void* handle, const wchar_t* url) { auto v = get(handle); if (!url) return E_INVALIDARG; auto hr = ready(v); return FAILED(hr) ? hr : v->webview->Navigate(url); }
extern "C" HRESULT __cdecl pw_back(void* handle) { auto v = get(handle); auto hr = ready(v); return FAILED(hr) ? hr : v->webview->GoBack(); }
extern "C" HRESULT __cdecl pw_forward(void* handle) { auto v = get(handle); auto hr = ready(v); return FAILED(hr) ? hr : v->webview->GoForward(); }
extern "C" HRESULT __cdecl pw_reload(void* handle) { auto v = get(handle); auto hr = ready(v); return FAILED(hr) ? hr : v->webview->Reload(); }

extern "C" HRESULT __cdecl pw_stop(void* handle) { auto v = get(handle); auto hr = ready(v); return FAILED(hr) ? hr : v->webview->Stop(); }

extern "C" HRESULT __cdecl pw_open_downloads(void* handle) {
    auto v = get(handle);
    auto hr = ready(v);
    if (FAILED(hr)) return hr;
    ComPtr<ICoreWebView2_9> extended;
    hr = v->webview.As(&extended);
    if (FAILED(hr)) return hr;
    return extended->OpenDefaultDownloadDialog();
}

extern "C" HRESULT __cdecl pw_clear_website_data(void* handle, int kind) {
    if (!handle) return E_INVALIDARG;
    Handle v = *static_cast<Handle*>(handle);
    auto hr = ready(v.get());
    if (FAILED(hr)) return hr;
    COREWEBVIEW2_BROWSING_DATA_KINDS data;
    switch (kind) {
        case 1: data = COREWEBVIEW2_BROWSING_DATA_KINDS_COOKIES; break;
        case 2: data = COREWEBVIEW2_BROWSING_DATA_KINDS_DISK_CACHE; break;
        case 3: data = COREWEBVIEW2_BROWSING_DATA_KINDS_ALL_SITE; break;
        default: return E_INVALIDARG;
    }
    ComPtr<ICoreWebView2_13> webview13;
    hr = v->webview.As(&webview13);
    if (FAILED(hr)) return hr;
    ComPtr<ICoreWebView2Profile> profile;
    hr = webview13->get_Profile(&profile);
    if (FAILED(hr)) return hr;
    if (!profile) return E_FAIL;
    ComPtr<ICoreWebView2Profile2> profile2;
    hr = profile.As(&profile2);
    if (FAILED(hr)) return hr;
    return profile2->ClearBrowsingData(data,
        Callback<ICoreWebView2ClearBrowsingDataCompletedHandler>(
            [v](HRESULT result) -> HRESULT {
                v->emit(10, L"", static_cast<int>(result));
                return S_OK;
            }).Get());
}
