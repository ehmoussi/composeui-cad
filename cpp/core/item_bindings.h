#pragma once

#include "core/model_items.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/model_keys.h"

#include <cstddef>
#include <optional>
#include <string>
#include <vector>

#include <nanobind/nanobind.h>
#include <nanobind/stl/string.h>

// What the Python classes of the items of a model have in common
namespace composeui_cad
{

template <typename T> nanobind::tuple to_tuple(const std::vector<T> &values)
{
  nanobind::list items;
  for (const T &value : values)
  {
    items.append(value);
  }
  return nanobind::tuple(items);
}

std::optional<std::string> to_text(const std::optional<FileColor> &color);

template <typename Item>
nanobind::tuple make_items(const nanobind::object &owner, const CadModel &model,
                           const std::vector<typename ItemSequence<Item>::ItemNumber> &numbers)
{
  nanobind::list items;
  for (const auto number : numbers)
  {
    items.append(Item(owner, model, number));
  }
  return nanobind::tuple(items);
}

// The items for these edges or vertices of the model
template <typename Item, typename Source>
nanobind::tuple make_boundary_items(const Source &source, const ShapeIndex &shapes)
{
  return make_items<Item>(source.owner(), source.model(),
                          Item::find_index(source.model()).find_numbers(shapes));
}

template <typename Item> ItemSequence<Item> list_all(const nanobind::object &owner)
{
  const auto &model = nanobind::cast<const CadModel &>(owner);
  return {owner, model, static_cast<std::size_t>(Item::find_index(model).size())};
}

template <typename Item>
nanobind::tuple find_by_key(const nanobind::object &owner, const std::string &key)
{
  const auto &model = nanobind::cast<const CadModel &>(owner);
  const std::optional<BoundaryOrigin> origin = parse_boundary_key(*model.file(), key, Item::MARK);
  return make_items<Item>(owner, model,
                          origin ? Item::find_index(model).origins().find(*origin)
                                 : std::vector<typename ItemSequence<Item>::ItemNumber>());
}

// What an item of an earlier or a later model is in this one
template <typename Item>
nanobind::tuple find_by_item(const nanobind::object &owner, const Item &item)
{
  const auto &model = nanobind::cast<const CadModel &>(owner);
  return make_items<Item>(owner, model,
                          model.history().find(item.model().history(), item.number()));
}

template <typename Item> std::optional<std::string> find_key(const Item &item)
{
  const std::optional<BoundaryOrigin> &origin =
      Item::find_index(item.model()).origins().key(item.number());
  return origin ? std::optional(make_boundary_key(*item.model().file(), *origin, Item::MARK))
                : std::nullopt;
}

nanobind::tuple list_loops(const FaceItem &face);

// Python cannot change these objects, so a copy can be the same object.
template <typename T> void bind_copies(nanobind::class_<T> &bound)
{
  bound.def("__copy__", [](const nanobind::object &self) { return self; })
      .def("__deepcopy__",
           [](const nanobind::object &self, const nanobind::handle & /*memo*/) { return self; });
}

// What the items of a model have in common. Two objects are equal if they are the same item of the
// same model.
template <typename Item>
nanobind::class_<Item> bind_item(nanobind::module_ &m, const char *name, const char *doc)
{
  auto bound = nanobind::class_<Item>(m, name, doc);
  bind_copies(bound);
  bound
      .def(
          "__eq__", [](const Item &item, const Item &other) { return item.is_same(other); },
          nanobind::is_operator())
      .def("__hash__", [](const Item &item) { return item.hash(); })
      .def_prop_ro("model", [](const Item &item) { return item.owner(); }, R"pbdoc(
      The model that has it. The model stays in memory as long as this object.
  )pbdoc");
  return bound;
}

// A negative index counts from the end, as in Python.
template <typename Item> Item get_item(const ItemSequence<Item> &items, std::ptrdiff_t index)
{
  const auto size = static_cast<std::ptrdiff_t>(items.size());
  if (index < -size || index >= size)
  {
    throw nanobind::index_error("There is no item at this index");
  }
  return items.get(static_cast<std::size_t>(index < 0 ? index + size : index));
}

template <typename Item>
nanobind::tuple get_slice(const ItemSequence<Item> &items, const nanobind::slice &slice)
{
  const auto [start, stop, step, length] = slice.compute(items.size());
  nanobind::list result;
  for (std::size_t count = 0; count < length; ++count)
  {
    const auto place = start + static_cast<std::ptrdiff_t>(count) * step;
    result.append(items.get(static_cast<std::size_t>(place)));
  }
  return nanobind::tuple(result);
}

template <typename Item> std::size_t find_place(const ItemSequence<Item> &items, const Item &item)
{
  const std::optional<std::size_t> place = items.find(item);
  if (!place)
  {
    throw nanobind::value_error("The item is not here");
  }
  return *place;
}

// The methods of `collections.abc.Sequence`. Python iterates with `__getitem__` and its error.
template <typename Item> void bind_sequence(nanobind::module_ &m, const char *name)
{
  using Items = ItemSequence<Item>;
  auto bound = nanobind::class_<Items>(m, name);
  bind_copies(bound);
  bound
      .def("__repr__",
           [](const nanobind::object &self) { return nanobind::repr(nanobind::tuple(self)); })
      .def(
          "__eq__", [](const Items &items, const Items &other) { return items.is_same(other); },
          nanobind::is_operator())
      .def("__hash__", &Items::hash)
      .def("__len__", &Items::size)
      .def("__getitem__", &get_item<Item>)
      .def("__getitem__", &get_slice<Item>)
      .def(
          "__contains__",
          [](const Items &items, const nanobind::handle &other) {
            return nanobind::isinstance<Item>(other) &&
                   items.find(nanobind::cast<const Item &>(other));
          },
          nanobind::arg().none())
      .def("count", [](const Items &items, const Item &item) { return items.find(item) ? 1 : 0; })
      .def("index", &find_place<Item>);
}

} // namespace composeui_cad
