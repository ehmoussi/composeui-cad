#include "viewer/gl_operation.h"

#include <exception>
#include <string>

std::string exception_message(const std::exception_ptr &error)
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
