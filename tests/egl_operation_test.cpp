#include "../src/egl_operation.h"

#include <cassert>
#include <string>

int main()
{
  int restores = 0;
  assert(egl_run_operation([] { return 42; }, [&] { ++restores; }) == 42);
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
