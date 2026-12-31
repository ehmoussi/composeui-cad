#pragma once

#include <exception>
#include <optional>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>

class ContextRestoreError : public std::runtime_error
{
public:
  using std::runtime_error::runtime_error;
};

inline std::string exception_message(const std::exception_ptr &error)
{
  try
  {
    std::rethrow_exception(error);
  }
  catch (const std::exception &exception)
  {
    return exception.what();
  }
  catch (...)
  {
    return "unknown exception";
  }
}

template <typename Restore>
void gl_finish_operation(const std::exception_ptr &operation_error, Restore &&restore)
{
  try
  {
    std::forward<Restore>(restore)();
  }
  catch (...)
  {
    if (!operation_error)
    {
      throw;
    }
    const auto restore_error = std::current_exception();
    throw ContextRestoreError("OpenGL operation failed: " + exception_message(operation_error) +
                              "; context restoration failed: " + exception_message(restore_error));
  }
  if (operation_error)
  {
    std::rethrow_exception(operation_error);
  }
}

template <typename Operation, typename Restore>
auto gl_run_operation(Operation &&operation, Restore &&restore) -> decltype(operation())
{
  using Result = decltype(operation());
  std::exception_ptr operation_error;
  if constexpr (std::is_void_v<Result>)
  {
    try
    {
      std::forward<Operation>(operation)();
    }
    catch (...)
    {
      operation_error = std::current_exception();
    }
    gl_finish_operation(operation_error, std::forward<Restore>(restore));
  }
  else
  {
    std::optional<Result> result;
    try
    {
      result.emplace(std::forward<Operation>(operation)());
    }
    catch (...)
    {
      operation_error = std::current_exception();
    }
    gl_finish_operation(operation_error, std::forward<Restore>(restore));
    return std::move(*result);
  }
}
