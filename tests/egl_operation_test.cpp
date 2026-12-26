#include "../src/egl_operation.h"

#include <cassert>
#include <exception>
#include <iostream>
#include <stdexcept>
#include <string>

namespace
{

void test_egl_run_operation()
{
  int restores = 0;
  constexpr int expected = 42;
  const int result = egl_run_operation([] { return expected; }, [&] { ++restores; });
  assert(result == expected);
  assert(restores == 1);

  try
  {
    egl_run_operation([] { throw std::logic_error("operation error"); }, [&] { ++restores; });
    assert(false);
  }
  catch (const std::logic_error &error)
  {
    assert(std::string(error.what()) == "operation error");
  }
  assert(restores == 2);

  try
  {
    egl_run_operation([] {},
                      [&] {
                        ++restores;
                        throw EglContextRestoreError("restore error");
                      });
    assert(false);
  }
  catch (const EglContextRestoreError &error)
  {
    assert(std::string(error.what()) == "restore error");
  }
  assert(restores == 3);

  try
  {
    egl_run_operation([] { throw std::logic_error("operation error"); },
                      [&] {
                        ++restores;
                        throw EglContextRestoreError("restore error");
                      });
    assert(false);
  }
  catch (const EglContextRestoreError &error)
  {
    const std::string message(error.what());
    assert(message.find("operation error") != std::string::npos);
    assert(message.find("restore error") != std::string::npos);
  }
  assert(restores == 4);
}

} // namespace

int main()
{
  try
  {
    test_egl_run_operation();
  }
  catch (const std::exception &error)
  {
    std::cerr << error.what() << '\n';
    return 1;
  }
  return 0;
}
