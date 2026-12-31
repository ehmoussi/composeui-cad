#include "../cpp/viewer/gl_operation.h"

#include <cassert>
#include <exception>
#include <iostream>
#include <stdexcept>
#include <string>

namespace
{

void test_result_of_an_operation()
{
  int restores = 0;
  constexpr int expected = 42;
  const int result = gl_run_operation([] { return expected; }, [&] { ++restores; });
  assert(result == expected);
  assert(restores == 1);
}

void test_failed_operation()
{
  int restores = 0;
  try
  {
    gl_run_operation([] { throw std::logic_error("operation error"); }, [&] { ++restores; });
    assert(false);
  }
  catch (const std::logic_error &error)
  {
    assert(std::string(error.what()) == "operation error");
  }
  assert(restores == 1);
}

void test_failed_restoration()
{
  int restores = 0;
  try
  {
    gl_run_operation([] {},
                     [&] {
                       ++restores;
                       throw ContextRestoreError("restore error");
                     });
    assert(false);
  }
  catch (const ContextRestoreError &error)
  {
    assert(std::string(error.what()) == "restore error");
  }
  assert(restores == 1);
}

void test_failed_operation_and_restoration()
{
  int restores = 0;
  try
  {
    gl_run_operation([] { throw std::logic_error("operation error"); },
                     [&] {
                       ++restores;
                       throw ContextRestoreError("restore error");
                     });
    assert(false);
  }
  catch (const ContextRestoreError &error)
  {
    const std::string message(error.what());
    assert(message.find("operation error") != std::string::npos);
    assert(message.find("restore error") != std::string::npos);
  }
  assert(restores == 1);
}

} // namespace

int main()
{
  try
  {
    test_result_of_an_operation();
    test_failed_operation();
    test_failed_restoration();
    test_failed_operation_and_restoration();
  }
  catch (const std::exception &error)
  {
    std::cerr << error.what() << '\n';
    return 1;
  }
  return 0;
}
