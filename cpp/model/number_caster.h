#pragma once

#include "model/number.h"

#include <cstdint>

#include <nanobind/nanobind.h>

// Python gives and receives a number as an `int`. nanobind requires the name of this class and
// those of its members.
template <typename Kind> struct nanobind::detail::type_caster<composeui_cad::Number<Kind>>
{
public:
  using Value = composeui_cad::Number<Kind>;
  template <typename Wanted> using Cast = Value;
  static constexpr auto Name = const_name("int");

  template <typename Wanted> static constexpr bool can_cast()
  {
    return true;
  }

  explicit operator Value() const
  {
    return _number;
  }

  bool from_python(handle source, std::uint8_t flags, cleanup_list *cleanup) noexcept
  {
    make_caster<int> number;
    if (!number.from_python(source, flags, cleanup))
    {
      return false;
    }
    _number = Value(number.value);
    return true;
  }

  static handle from_cpp(Value number, rv_policy policy, cleanup_list *cleanup) noexcept
  {
    return make_caster<int>::from_cpp(number.value(), policy, cleanup);
  }

private:
  Value _number;
};
