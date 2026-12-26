#include <dlfcn.h>
#include <stdexcept>

namespace
{

bool armed = false;
bool fail_cleanup = false;
bool fail_remove = false;
bool fail_fit = false;

template <typename Function> Function load_occt_function(const char *name)
{
  // The test gives the path of the OCCT library when it compiles this file.
  void *library = dlopen(OCCT_LIBRARY, RTLD_NOW | RTLD_LOCAL);
  // NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast)  # dlsym returns a generic pointer.
  return reinterpret_cast<Function>(dlsym(library, name));
}

} // namespace

extern "C" void inject_occt_display_failure()
{
  armed = true;
}

extern "C" void inject_occt_cleanup_failure()
{
  fail_cleanup = true;
}

extern "C" void inject_occt_remove_failure()
{
  fail_remove = true;
}

extern "C" void inject_occt_fit_failure()
{
  fail_fit = true;
}

extern "C" void
_ZN22AIS_InteractiveContext7DisplayERKN11opencascade6handleI21AIS_InteractiveObjectEEb(
    void *context, const void *object, bool update)
{
  using Display = void (*)(void *, const void *, bool);
  static const auto display = load_occt_function<Display>(
      "_ZN22AIS_InteractiveContext7DisplayERKN11opencascade6handleI21AIS_InteractiveObjectEEb");
  display(context, object, update);
  if (armed)
  {
    armed = false;
    throw std::runtime_error("injected display failure");
  }
}

extern "C" void
_ZN22AIS_InteractiveContext6RemoveERKN11opencascade6handleI21AIS_InteractiveObjectEEb(
    void *context, const void *object, bool update)
{
  using Remove = void (*)(void *, const void *, bool);
  static const auto remove = load_occt_function<Remove>(
      "_ZN22AIS_InteractiveContext6RemoveERKN11opencascade6handleI21AIS_InteractiveObjectEEb");
  if (fail_cleanup)
  {
    fail_cleanup = false;
    throw std::runtime_error("injected cleanup failure");
  }
  remove(context, object, update);
  if (fail_remove)
  {
    fail_remove = false;
    throw std::runtime_error("injected removal failure");
  }
}

extern "C" void _ZN8V3d_View6FitAllEdb(void *view, double margin, bool update)
{
  using Fit = void (*)(void *, double, bool);
  static const auto fit = load_occt_function<Fit>("_ZN8V3d_View6FitAllEdb");
  fit(view, margin, update);
  if (fail_fit)
  {
    fail_fit = false;
    throw std::runtime_error("injected fitting failure");
  }
}
