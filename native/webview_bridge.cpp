#if !defined(_M_X64)
#error Parware WebView2 bridge requires an x64 MSVC target.
#endif

#include "webview_bridge.h"
#include <WebView2.h>
#include <wrl.h>
#include <cwchar>
#include <memory>
#include <map>
#include <limits>
#include <new>
#include <string>
#include <utility>

using Microsoft::WRL::Callback;
using Microsoft::WRL::ComPtr;

namespace {
struct PendingPermission {
    ComPtr<ICoreWebView2PermissionRequestedEventArgs> args;
    ComPtr<ICoreWebView2Deferral> deferral;
};
struct DownloadWatch {
    ComPtr<ICoreWebView2DownloadOperation> operation;
    EventRegistrationToken bytes_token{}, state_token{};
    bool bytes_registered = false, state_registered = false;
    void detach() {
        if (operation && bytes_registered) operation->remove_BytesReceivedChanged(bytes_token);
        if (operation && state_registered) operation->remove_StateChanged(state_token);
        bytes_registered = state_registered = false;
        operation.Reset();
    }
};
struct View {
    HWND child = nullptr;
    ParwareCallback callback = nullptr;
    void* context = nullptr;
    bool closed = false;
    ComPtr<ICoreWebView2Environment> environment;
    ComPtr<ICoreWebView2Controller> controller;
    ComPtr<ICoreWebView2> webview;
    ComPtr<ICoreWebView2_4> download_webview;
    ComPtr<ICoreWebView2_8> audio_webview;
    EventRegistrationToken audio_token{}, muted_token{};
    bool audio_registered = false, muted_registered = false;
    void audio_state() {
        if (!audio_webview) return;
        BOOL playing = FALSE, muted = FALSE;
        if (SUCCEEDED(audio_webview->get_IsDocumentPlayingAudio(&playing)) && SUCCEEDED(audio_webview->get_IsMuted(&muted)))
            emit(14, L"", (playing ? 1 : 0) | (muted ? 2 : 0));
    }
    EventRegistrationToken download_token{};
    bool download_registered = false;
    int next_download = 1;
    std::map<int, DownloadWatch> downloads;
    // Run outside the operation's own callbacks. A confirmed cancelled or
    // completed operation cannot resume; sweep even when its Python snapshot
    // was malformed or could not be delivered.
    void sweep_terminal_downloads() {
        for (auto it = downloads.begin(); it != downloads.end();) {
            auto op = it->second.operation;
            COREWEBVIEW2_DOWNLOAD_STATE state{};
            COREWEBVIEW2_DOWNLOAD_INTERRUPT_REASON reason{};
            bool terminal = op && SUCCEEDED(op->get_State(&state)) &&
                (state == COREWEBVIEW2_DOWNLOAD_STATE_COMPLETED ||
                 (state == COREWEBVIEW2_DOWNLOAD_STATE_INTERRUPTED &&
                  SUCCEEDED(op->get_InterruptReason(&reason)) &&
                  reason == COREWEBVIEW2_DOWNLOAD_INTERRUPT_REASON_USER_CANCELED));
            if (terminal) {
                it->second.detach();
                it = downloads.erase(it);
            } else ++it;
        }
    }
    void report_download(int id) {
        auto it = downloads.find(id);
        if (closed || it == downloads.end() || !it->second.operation) return;
        auto op = it->second.operation;
        INT64 received = 0, total = -1;
        BOOL can_resume = FALSE;
        COREWEBVIEW2_DOWNLOAD_STATE state{};
        COREWEBVIEW2_DOWNLOAD_INTERRUPT_REASON reason{};
        LPWSTR uri = nullptr, path = nullptr;
        HRESULT hr = op->get_State(&state);
        if (SUCCEEDED(hr)) hr = op->get_BytesReceived(&received);
        if (SUCCEEDED(hr)) hr = op->get_TotalBytesToReceive(&total);
        if (SUCCEEDED(hr)) hr = op->get_InterruptReason(&reason);
        if (SUCCEEDED(hr)) hr = op->get_CanResume(&can_resume);
        if (SUCCEEDED(hr)) hr = op->get_Uri(&uri);
        if (SUCCEEDED(hr)) hr = op->get_ResultFilePath(&path);
        if (SUCCEEDED(hr) && uri && path) {
            try {
                std::wstring u(uri), p(path);
                if (u.size() <= 8192 && p.size() <= 32767 && u.find_first_of(L"\r\n") == std::wstring::npos && p.find_first_of(L"\r\n") == std::wstring::npos) {
                    auto text = std::to_wstring(static_cast<int>(state)) + L"\n" +
                        std::to_wstring(static_cast<int>(reason)) + L"\n" + std::to_wstring(received) + L"\n" +
                        std::to_wstring(total) + L"\n" + (can_resume ? L"1\n" : L"0\n") + u + L"\n" + p;
                    emit(17, text.c_str(), id);
                }
            } catch (...) { error(L"Could not report download state", E_OUTOFMEMORY); }
        } else if (FAILED(hr)) error(L"Could not inspect download operation", hr);
        CoTaskMemFree(uri); CoTaskMemFree(path);
    }
    EventRegistrationToken permission_token{};
    bool permission_registered = false;
    EventRegistrationToken new_window_token{};
    bool new_window_registered = false;
    int next_permission = 1;
    std::map<int, PendingPermission> permissions;
    HRESULT respond_permission(int id, bool allow) {
        auto it = permissions.find(id);
        if (it == permissions.end()) return E_INVALIDARG;
        auto pending = std::move(it->second);
        permissions.erase(it); // Remove before completing: completion may reenter.
        HRESULT state_hr = pending.args->put_State(allow ? COREWEBVIEW2_PERMISSION_STATE_ALLOW : COREWEBVIEW2_PERMISSION_STATE_DENY);
        if (FAILED(state_hr)) pending.args->put_State(COREWEBVIEW2_PERMISSION_STATE_DENY);
        HRESULT complete_hr = pending.deferral->Complete();
        return FAILED(state_hr) ? state_hr : complete_hr;
    }
    void cancel_permissions() {
        while (!permissions.empty()) {
            int id = permissions.begin()->first;
            respond_permission(id, false);
            emit(13, L"", id);
        }
    }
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
        cancel_permissions();
        if (permission_registered && webview) webview->remove_PermissionRequested(permission_token);
        permission_registered = false;
        if (new_window_registered && webview) webview->remove_NewWindowRequested(new_window_token);
        new_window_registered = false;
        if (audio_webview) {
            if (audio_registered) audio_webview->remove_IsDocumentPlayingAudioChanged(audio_token);
            if (muted_registered) audio_webview->remove_IsMutedChanged(muted_token);
        }
        audio_registered = muted_registered = false;
        audio_webview.Reset();
        for (auto& entry : downloads) entry.second.detach();
        downloads.clear();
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
            v->cancel_permissions();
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
            v->cancel_permissions();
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
    // Fail closed if the runtime cannot keep app-managed decisions out of its
    // own profile. Never hand an unattended request to WebView2's default UI.
    hr = v->webview->add_PermissionRequested(Callback<ICoreWebView2PermissionRequestedEventHandler>(
        [v](ICoreWebView2*, ICoreWebView2PermissionRequestedEventArgs* args) -> HRESULT {
            if (v->closed || !args) return S_OK;
            ComPtr<ICoreWebView2PermissionRequestedEventArgs3> extended;
            COREWEBVIEW2_PERMISSION_KIND kind{};
            BOOL gesture = FALSE;
            LPWSTR raw_uri = nullptr;
            ComPtr<ICoreWebView2Deferral> deferral;
            if (FAILED(args->QueryInterface(IID_PPV_ARGS(&extended))) ||
                FAILED(extended->put_SavesInProfile(FALSE)) ||
                FAILED(args->get_PermissionKind(&kind)) || FAILED(args->get_IsUserInitiated(&gesture)) ||
                FAILED(args->get_Uri(&raw_uri)) || !raw_uri || v->permissions.size() >= 16 ||
                v->next_permission == std::numeric_limits<int>::max() || FAILED(args->GetDeferral(&deferral)) || !deferral) {
                if (raw_uri) CoTaskMemFree(raw_uri);
                args->put_State(COREWEBVIEW2_PERMISSION_STATE_DENY);
                if (deferral) deferral->Complete();
                return S_OK;
            }
            int id = v->next_permission++;
            try {
                std::wstring uri(raw_uri);
                CoTaskMemFree(raw_uri); raw_uri = nullptr;
                if (uri.size() > 8192 || uri.find(L'\n') != std::wstring::npos || uri.find(L'\r') != std::wstring::npos) {
                    args->put_State(COREWEBVIEW2_PERMISSION_STATE_DENY);
                    deferral->Complete(); return S_OK;
                }
                auto text = std::to_wstring(static_cast<int>(kind)) + L"\n" + (gesture ? L"1\n" : L"0\n") + uri;
                PendingPermission pending; pending.args = args; pending.deferral = deferral;
                v->permissions.emplace(id, std::move(pending));
                v->emit(12, text.c_str(), id);
            } catch (...) {
                if (raw_uri) CoTaskMemFree(raw_uri);
                auto it = v->permissions.find(id);
                if (it != v->permissions.end()) v->respond_permission(id, false);
                else { args->put_State(COREWEBVIEW2_PERMISSION_STATE_DENY); deferral->Complete(); }
            }
            return S_OK;
        }).Get(), &v->permission_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to permission requests", hr); return; }
    v->permission_registered = true;
    // Convert browser-created windows into app-managed tabs. Mark the request
    // handled before notifying Python so WebView2 never creates a second window.
    hr = v->webview->add_NewWindowRequested(Callback<ICoreWebView2NewWindowRequestedEventHandler>(
        [v](ICoreWebView2*, ICoreWebView2NewWindowRequestedEventArgs* args) -> HRESULT {
            if (v->closed || !args) return S_OK;
            LPWSTR raw_uri = nullptr;
            HRESULT uri_hr = args->get_Uri(&raw_uri);
            HRESULT handled_hr = args->put_Handled(TRUE);
            if (FAILED(handled_hr)) {
                if (raw_uri) CoTaskMemFree(raw_uri);
                return handled_hr;
            }
            if (SUCCEEDED(uri_hr) && raw_uri) {
                std::wstring uri(raw_uri);
                CoTaskMemFree(raw_uri);
                if (uri.size() <= 8192 && (uri.rfind(L"https://", 0) == 0 || uri.rfind(L"http://", 0) == 0))
                    v->emit(16, uri.c_str());
            }
            return S_OK;
        }).Get(), &v->new_window_token);
    if (FAILED(hr)) { v->error(L"Could not subscribe to new-window events", hr); return; }
    v->new_window_registered = true;
    // Observational only: do not suppress the WebView2 default download dialog
    // or change its destination. Older runtimes may not expose this interface.
    if (SUCCEEDED(v->webview.As(&v->download_webview))) {
        hr = v->download_webview->add_DownloadStarting(
            Callback<ICoreWebView2DownloadStartingEventHandler>(
                [v](ICoreWebView2*, ICoreWebView2DownloadStartingEventArgs* args) -> HRESULT {
                    if (v->closed || !args) return S_OK;
                    v->emit(11);
                    v->sweep_terminal_downloads();
                    if (v->downloads.size() >= 256 || v->next_download == std::numeric_limits<int>::max()) {
                        v->error(L"Download tracking limit reached; use WebView2 Downloads", E_OUTOFMEMORY);
                        return S_OK;
                    }
                    ComPtr<ICoreWebView2DownloadOperation> op;
                    HRESULT result = args->get_DownloadOperation(&op);
                    if (FAILED(result) || !op) { v->error(L"Could not observe download", FAILED(result) ? result : E_FAIL); return S_OK; }
                    int id = v->next_download++;
                    try {
                        auto& watch = v->downloads[id]; watch.operation = op;
                        std::weak_ptr<View> weak = v;
                        result = op->add_BytesReceivedChanged(Callback<ICoreWebView2BytesReceivedChangedEventHandler>(
                            [weak, id](ICoreWebView2DownloadOperation*, IUnknown*) -> HRESULT {
                                if (auto owner = weak.lock()) owner->report_download(id); return S_OK;
                            }).Get(), &watch.bytes_token);
                        watch.bytes_registered = SUCCEEDED(result);
                        if (SUCCEEDED(result)) {
                            result = op->add_StateChanged(Callback<ICoreWebView2StateChangedEventHandler>(
                                [weak, id](ICoreWebView2DownloadOperation*, IUnknown*) -> HRESULT {
                                    if (auto owner = weak.lock()) owner->report_download(id); return S_OK;
                                }).Get(), &watch.state_token);
                            watch.state_registered = SUCCEEDED(result);
                        }
                        if (FAILED(result)) {
                            watch.detach(); v->downloads.erase(id);
                            v->error(L"Could not subscribe to download updates", result);
                        } else v->report_download(id);
                    } catch (...) {
                        // Registration may have succeeded before allocation or
                        // reporting failed. Do not leave a partial watch behind.
                        auto it = v->downloads.find(id);
                        if (it != v->downloads.end()) {
                            it->second.detach();
                            v->downloads.erase(it);
                        }
                        v->error(L"Could not track download", E_OUTOFMEMORY);
                    }
                    return S_OK;
                }).Get(), &v->download_token);
        v->download_registered = SUCCEEDED(hr);
        if (FAILED(hr)) v->download_webview.Reset();
    }
    if (SUCCEEDED(v->webview.As(&v->audio_webview))) {
        hr = v->audio_webview->add_IsDocumentPlayingAudioChanged(
            Callback<ICoreWebView2IsDocumentPlayingAudioChangedEventHandler>(
                [v](ICoreWebView2*, IUnknown*) -> HRESULT { if (!v->closed) v->audio_state(); return S_OK; }
            ).Get(), &v->audio_token);
        v->audio_registered = SUCCEEDED(hr);
        hr = v->audio_webview->add_IsMutedChanged(
            Callback<ICoreWebView2IsMutedChangedEventHandler>(
                [v](ICoreWebView2*, IUnknown*) -> HRESULT { if (!v->closed) v->audio_state(); return S_OK; }
            ).Get(), &v->muted_token);
        v->muted_registered = SUCCEEDED(hr);
        if (v->audio_registered && v->muted_registered) v->audio_state();
        else {
            if (v->audio_registered) v->audio_webview->remove_IsDocumentPlayingAudioChanged(v->audio_token);
            if (v->muted_registered) v->audio_webview->remove_IsMutedChanged(v->muted_token);
            v->audio_registered = v->muted_registered = false;
            v->audio_webview.Reset();
        }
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

extern "C" HRESULT __cdecl pw_permission_response(void* handle, int id, int allow) {
    auto v = get(handle);
    if (!v || v->closed || id <= 0 || (allow != 0 && allow != 1)) return E_INVALIDARG;
    return v->respond_permission(id, allow == 1);
}

extern "C" HRESULT __cdecl pw_set_audio_muted(void* handle, int muted) {
    auto v = get(handle);
    auto hr = ready(v);
    if (FAILED(hr)) return hr;
    if (muted != 0 && muted != 1) return E_INVALIDARG;
    if (!v->audio_webview || !v->audio_registered || !v->muted_registered) return E_NOINTERFACE;
    return v->audio_webview->put_IsMuted(muted ? TRUE : FALSE);
}

// Execute only a user-requested media script supplied by the Python adapter.
extern "C" HRESULT __cdecl pw_media_script(void* handle, int request_id, const wchar_t* script) {
    if (!handle || !script || request_id <= 0 || wcsnlen_s(script, 32769) > 32768) return E_INVALIDARG;
    Handle v = *static_cast<Handle*>(handle);
    HRESULT hr = ready(v.get());
    if (FAILED(hr)) return hr;
    return v->webview->ExecuteScript(script,
        Callback<ICoreWebView2ExecuteScriptCompletedHandler>(
            [v, request_id](HRESULT result, LPCWSTR json) -> HRESULT {
                if (FAILED(result) || !json || wcsnlen_s(json, 8193) > 8192)
                    v->emit(15, L"null", request_id);
                else v->emit(15, json, request_id);
                return S_OK;
            }).Get());
}

// Commands act on the live operation; state is reported only by WebView2 events.
extern "C" HRESULT __cdecl pw_download_action(void* handle, int id, int action) {
    auto v = get(handle);
    if (!v || v->closed) return E_INVALIDARG;
    auto it = v->downloads.find(id);
    if (it == v->downloads.end() || !it->second.operation) return E_INVALIDARG;
    auto op = it->second.operation;
    if (action == 1) return op->Pause();
    if (action == 2) { BOOL allowed = FALSE; HRESULT hr = op->get_CanResume(&allowed);
        return FAILED(hr) ? hr : (allowed ? op->Resume() : E_ACCESSDENIED); }
    if (action == 3) return op->Cancel();
    return E_INVALIDARG;
}

// Called on the GUI thread outside the event callback, after the terminal
// snapshot was delivered. Interrupted downloads can auto-resume; only a
// confirmed completion or user cancellation is safe to release here.
extern "C" HRESULT __cdecl pw_download_release(void* handle, int id) {
    auto v = get(handle);
    if (!v || v->closed || id <= 0) return E_INVALIDARG;
    auto it = v->downloads.find(id);
    if (it == v->downloads.end()) return S_FALSE; // Already swept or released.
    if (!it->second.operation) return E_FAIL;
    COREWEBVIEW2_DOWNLOAD_STATE state{};
    HRESULT hr = it->second.operation->get_State(&state);
    if (FAILED(hr)) return hr;
    if (state != COREWEBVIEW2_DOWNLOAD_STATE_COMPLETED) {
        COREWEBVIEW2_DOWNLOAD_INTERRUPT_REASON reason{};
        if (state != COREWEBVIEW2_DOWNLOAD_STATE_INTERRUPTED) return E_PENDING;
        hr = it->second.operation->get_InterruptReason(&reason);
        if (FAILED(hr)) return hr;
        if (reason != COREWEBVIEW2_DOWNLOAD_INTERRUPT_REASON_USER_CANCELED) return E_PENDING;
    }
    it->second.detach();
    v->downloads.erase(it);
    return S_OK;
}
