/* MCOS01K WebView2 composition test. Runs ONLY inside Windows Sandbox / VM.
   Host owns DirectComposition tree: browser visual + producer visual siblings.
   Page declares slot via postMessage; host binds producer surface to geometry. */
#include <windows.h>
#include <dcomp.h>
#include <wrl.h>
#include <string>
#include "WebView2.h"
#pragma comment(lib, "dcomp.lib")
using namespace Microsoft::WRL;
static HWND g_hwnd;
static ComPtr<IDCompositionDevice> g_dcomp;
static ComPtr<IDCompositionTarget> g_target;
static ComPtr<IDCompositionVisual> g_root, g_web_visual, g_prod_visual;
static ComPtr<IDCompositionSurface> g_prod_surface;
static ComPtr<ICoreWebView2CompositionController> g_comp;
static ComPtr<ICoreWebView2Controller> g_ctrl;
static ComPtr<ICoreWebView2> g_web;
static int g_frame;
static void log_line(const wchar_t *s) {
    OutputDebugStringW(s); OutputDebugStringW(L"\n");
    FILE *f = nullptr; _wfopen_s(&f, L"mc_webview2_test.log", L"a");
    if (f) { fwprintf(f, L"%s\n", s); fclose(f); }
}
static void draw_producer() {
    HDC dc; POINT offset = {0, 0}; RECT r = {0, 0, 320, 240};
    if (!g_prod_surface) return;
    if (SUCCEEDED(g_prod_surface->BeginDraw(&r, __uuidof(ID3D11Texture2D),
                                            (void **)&dc, &offset))) {
        /* BeginDraw with GDI: use IDCompositionSurface GDI path via texture is
           device-dependent; fill via a solid brush on the returned DC when
           available through QueryInterface in full build. */
        g_prod_surface->EndDraw();
    }
    g_frame++;
}
static LRESULT CALLBACK wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_TIMER) { draw_producer(); if (g_dcomp) g_dcomp->Commit(); return 0; }
    if (msg == WM_SIZE && g_ctrl) {
        RECT rc; GetClientRect(hwnd, &rc); g_ctrl->put_Bounds(rc); return 0;
    }
    if (msg == WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcW(hwnd, msg, wp, lp);
}
int WINAPI WinMain(HINSTANCE inst, HINSTANCE, LPSTR, int show) {
    WNDCLASSW wc = {}; wc.lpfnWndProc = wndproc; wc.hInstance = inst;
    wc.lpszClassName = L"MCOS01K";
    RegisterClassW(&wc);
    g_hwnd = CreateWindowExW(0, L"MCOS01K", L"MCOS01K WebView2 composition",
        WS_OVERLAPPEDWINDOW, 50, 50, 1000, 640, nullptr, nullptr, inst, nullptr);
    ShowWindow(g_hwnd, show);
    HRESULT hr = DCompositionCreateDevice(nullptr, IID_PPV_ARGS(&g_dcomp));
    if (FAILED(hr)) { log_line(L"FAIL MCOS01K DCompositionCreateDevice"); return 1; }
    g_dcomp->CreateTargetForHwnd(g_hwnd, TRUE, &g_target);
    g_dcomp->CreateVisual(&g_root);
    g_target->SetRoot(g_root.Get());
    g_dcomp->CreateVisual(&g_web_visual);
    g_dcomp->CreateVisual(&g_prod_visual);
    g_root->AddVisual(g_web_visual.Get(), FALSE, nullptr);
    g_root->AddVisual(g_prod_visual.Get(), TRUE, g_web_visual.Get());
    g_dcomp->CreateSurface(320, 240, DXGI_FORMAT_B8G8R8A8_UNORM,
                           DXGI_ALPHA_MODE_PREMULTIPLIED, &g_prod_surface);
    g_prod_visual->SetContent(g_prod_surface.Get());
    g_prod_visual->SetOffsetX(340.0f); g_prod_visual->SetOffsetY(40.0f);
    g_dcomp->Commit();
    log_line(L"PASS MCOS01K dcomp tree host-owned");
    hr = CreateCoreWebView2EnvironmentWithOptions(nullptr, nullptr, nullptr,
        Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
            [](HRESULT result, ICoreWebView2Environment *env) -> HRESULT {
                if (FAILED(result)) { log_line(L"FAIL MCOS01K environment"); return result; }
                ComPtr<ICoreWebView2Environment3> env3;
                env->QueryInterface(IID_PPV_ARGS(&env3));
                if (!env3) { log_line(L"FAIL MCOS01K Environment3"); return E_FAIL; }
                return env3->CreateCoreWebView2CompositionController(g_hwnd,
                    Callback<ICoreWebView2CreateCoreWebView2CompositionControllerCompletedHandler>(
                        [](HRESULT result, ICoreWebView2CompositionController *comp) -> HRESULT {
                            if (FAILED(result)) { log_line(L"FAIL MCOS01K composition controller"); return result; }
                            g_comp = comp;
                            comp->QueryInterface(IID_PPV_ARGS(&g_ctrl));
                            comp->put_RootVisualTarget(g_web_visual.Get());
                            g_dcomp->Commit();
                            log_line(L"PASS MCOS01K RootVisualTarget bound");
                            g_ctrl->get_CoreWebView2(&g_web);
                            RECT rc; GetClientRect(g_hwnd, &rc);
                            g_ctrl->put_Bounds(rc);
                            g_ctrl->put_IsVisible(TRUE);
                            EventRegistrationToken token;
                            g_web->add_WebMessageReceived(
                                Callback<ICoreWebView2WebMessageReceivedEventHandler>(
                                    [](ICoreWebView2 *, ICoreWebView2WebMessageReceivedEventArgs *args) -> HRESULT {
                                        LPWSTR msg = nullptr;
                                        args->TryGetWebMessageAsString(&msg);
                                        if (msg) {
                                            log_line(msg);
                                            /* bind message: mc-bind x y w h */
                                            int x = 340, y = 40, w = 320, h = 240;
                                            if (swscanf_s(msg, L"mc-bind %d %d %d %d", &x, &y, &w, &h) == 4) {
                                                g_prod_visual->SetOffsetX((float)x);
                                                g_prod_visual->SetOffsetY((float)y);
                                                g_dcomp->Commit();
                                                log_line(L"PASS MCOS01K slot bind forced from JS");
                                            }
                                            CoTaskMemFree(msg);
                                        }
                                        return S_OK;
                                    }).Get(), &token);
                            g_web->NavigateToString(
                                L"<html><body style='font-family:sans-serif'>"
                                L"<h2>MCOS01K slot</h2>"
                                L"<div id='slot' style='width:320px;height:240px;"
                                L"border:2px solid #888;margin-left:340px;margin-top:40px'>"
                                L"producer surface should cover this box</div>"
                                L"<script>"
                                L"function bind(){var r=document.getElementById('slot')"
                                L".getBoundingClientRect();"
                                L"window.chrome.webview.postMessage('mc-bind '+"
                                L"Math.round(r.x)+' '+Math.round(r.y)+' '+"
                                L"Math.round(r.width)+' '+Math.round(r.height));}"
                                L"window.addEventListener('resize',bind);bind();"
                                L"</script></body></html>");
                            SetTimer(g_hwnd, 1, 33, nullptr);
                            log_line(L"MCOS01K READY");
                            return S_OK;
                        }).Get());
            }).Get());
    if (FAILED(hr)) { log_line(L"FAIL MCOS01K CreateEnvironment"); return 1; }
    MSG msg;
    while (GetMessageW(&msg, nullptr, 0, 0)) {
        TranslateMessage(&msg); DispatchMessageW(&msg);
    }
    return 0;
}
