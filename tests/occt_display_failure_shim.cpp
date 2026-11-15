#include <dlfcn.h>
#include <cstdlib>
#include <stdexcept>

static bool armed = false;
static bool fail_cleanup = false;
static bool fail_remove = false;
static bool fail_fit = false;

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
  static auto display = reinterpret_cast<Display>(
      dlsym(dlopen(std::getenv("CAD_TEST_OCCT_LIBRARY"), RTLD_NOW | RTLD_LOCAL),
            "_ZN22AIS_InteractiveContext7DisplayERKN11opencascade6handleI21AIS_InteractiveObjectEEb"));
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
  static auto remove = reinterpret_cast<Remove>(
      dlsym(dlopen(std::getenv("CAD_TEST_OCCT_LIBRARY"), RTLD_NOW | RTLD_LOCAL),
            "_ZN22AIS_InteractiveContext6RemoveERKN11opencascade6handleI21AIS_InteractiveObjectEEb"));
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
  static auto fit = reinterpret_cast<Fit>(
      dlsym(dlopen(std::getenv("CAD_TEST_OCCT_LIBRARY"), RTLD_NOW | RTLD_LOCAL),
            "_ZN8V3d_View6FitAllEdb"));
  fit(view, margin, update);
  if (fail_fit)
  {
    fail_fit = false;
    throw std::runtime_error("injected fitting failure");
  }
}
