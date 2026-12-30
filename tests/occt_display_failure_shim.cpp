#include <atomic>
#include <chrono>
#include <cstring>
#include <dlfcn.h>
#include <stdexcept>
#include <sys/mman.h>
#include <thread>

namespace
{

bool armed = false;
bool fail_cleanup = false;
bool fail_remove = false;
bool fail_fit = false;
std::atomic<int> triangulations = 0;
std::atomic<bool> hold_triangulation = false;
bool crash_triangulation = false;
std::atomic<bool> lose_precision = false;
std::atomic<bool> crash_worker = false;
std::atomic<int> worker_crashes = 0;
std::thread::id reading_thread;
bool crash_parts = false;

template <typename Function> Function load_occt_function(const char *name)
{
  // The test gives the path of the OCCT library when it compiles this file.
  void *library = dlopen(OCCT_LIBRARY, RTLD_NOW | RTLD_LOCAL);
  // NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast)  # dlsym returns a generic pointer.
  return reinterpret_cast<Function>(dlsym(library, name));
}

void crash()
{
  void *protected_page = mmap(nullptr, 1, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  std::memset(protected_page, 0, 1);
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

extern "C" int count_occt_triangulations()
{
  return triangulations;
}

extern "C" void hold_occt_triangulation(bool hold)
{
  hold_triangulation = hold;
}

extern "C" void inject_occt_triangulation_crash()
{
  crash_triangulation = true;
}

extern "C" void inject_occt_worker_crash()
{
  crash_worker = true;
}

extern "C" int count_occt_worker_crashes()
{
  return worker_crashes;
}

extern "C" void inject_occt_precision_loss()
{
  lose_precision = true;
}

extern "C" void inject_occt_parts_crash()
{
  crash_parts = true;
}

// The reader calls this after each part of the file.
extern "C" void _ZN24XCAFPrs_DocumentExplorer4NextEv(void *explorer)
{
  using Next = void (*)(void *);
  static const auto next = load_occt_function<Next>("_ZN24XCAFPrs_DocumentExplorer4NextEv");
  if (crash_parts)
  {
    crash_parts = false;
    crash();
  }
  next(explorer);
}

// OCCT can give this tolerance to a very short edge: the square root of the largest number.
extern "C" void _ZNK12BRep_Builder10UpdateEdgeERK11TopoDS_Edged(const void *builder,
                                                                const void *edge, double tolerance)
{
  using Update = void (*)(const void *, const void *, double);
  static const auto update =
      load_occt_function<Update>("_ZNK12BRep_Builder10UpdateEdgeERK11TopoDS_Edged");
  constexpr double wrong_tolerance = 1.34e154;
  update(builder, edge, lose_precision.exchange(false) ? wrong_tolerance : tolerance);
}

extern "C" bool
_ZN28StdPrs_ToolTriangulatedShape10TessellateERK12TopoDS_ShapeRKN11opencascade6handleI12Prs3d_DrawerEE(
    const void *shape, const void *drawer)
{
  using Tessellate = bool (*)(const void *, const void *);
  static const auto tessellate =
      load_occt_function<Tessellate>("_ZN28StdPrs_ToolTriangulatedShape10TessellateERK12TopoDS_"
                                     "ShapeRKN11opencascade6handleI12Prs3d"
                                     "_DrawerEE");
  ++triangulations;
  reading_thread = std::this_thread::get_id();
  while (hold_triangulation)
  {
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
  }
  if (crash_triangulation)
  {
    crash();
  }
  return tessellate(shape, drawer);
}

// OCCT calls this for each face, inside the code where it handles a crash.
extern "C" bool _ZN20BRepMesh_FaceChecker7PerformEv(void *checker)
{
  using Perform = bool (*)(void *);
  static const auto perform = load_occt_function<Perform>("_ZN20BRepMesh_FaceChecker7PerformEv");
  if (std::this_thread::get_id() != reading_thread && crash_worker.exchange(false))
  {
    ++worker_crashes;
    crash();
  }
  // Leave a face to another thread. The limit is for a triangulation that uses only one.
  constexpr int longest_wait = 5000;
  for (int wait = 0; crash_worker && wait < longest_wait; ++wait)
  {
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
  }
  crash_worker = false;
  return perform(checker);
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

// The last step of a fit
extern "C" void _ZNK8V3d_View8AutoZFitEv(const void *view)
{
  using Fit = void (*)(const void *);
  static const auto fit = load_occt_function<Fit>("_ZNK8V3d_View8AutoZFitEv");
  fit(view);
  if (fail_fit)
  {
    fail_fit = false;
    throw std::runtime_error("injected fitting failure");
  }
}
