#include <nanobind/nanobind.h>
#include <nanobind/stl/string.h>

#include <string>

std::string hello_from_bin() { return "Hello from composeui-cad!"; }

NB_MODULE(_core, m) {
  m.doc() = "nanobind hello module";

  m.def("hello_from_bin", &hello_from_bin, R"pbdoc(
      A function that returns a Hello string.
  )pbdoc");
}
