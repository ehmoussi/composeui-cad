#pragma once

#include <utility>

#include <Standard_Handle.hxx>

// Create an OCCT object. Use it instead of `new`, so that a handle always owns the object.
template <typename T, typename... Args> Handle(T) make_handle(Args &&...args)
{
  // NOLINTNEXTLINE(cppcoreguidelines-owning-memory)  # The handle releases the object.
  return Handle(T)(new T(std::forward<Args>(args)...));
}
