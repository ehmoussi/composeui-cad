#pragma once

#include "core/shape_geometry.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/model_keys.h"
#include "model/number.h"
#include "model/part_faces.h"

#include <algorithm>
#include <cstddef>
#include <functional>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <TopoDS_Shape.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad
{

inline std::size_t hash_number(const CadModel &model, std::size_t number)
{
  constexpr std::size_t factor = 1000003;
  return (std::hash<const CadModel *>()(&model) * factor) ^ number;
}

// A part, a face, an edge, or another item of a model, as Python sees it: the model and a number.
// Python creates one when a program asks for it, and the model does not know it. It keeps its model
// alive.
template <typename ItemNumber> class ModelItem
{
public:
  // The number must be one of the model.
  ModelItem(nanobind::object owner, const CadModel &model, ItemNumber number)
      : _owner(std::move(owner)), _model(&model), _number(number)
  {
  }
  // The Python object of the model
  [[nodiscard]] const nanobind::object &owner() const
  {
    return _owner;
  }
  [[nodiscard]] const CadModel &model() const
  {
    return *_model;
  }
  [[nodiscard]] ItemNumber number() const
  {
    return _number;
  }
  [[nodiscard]] std::size_t hash() const
  {
    return hash_number(*_model, _number.index());
  }
  [[nodiscard]] bool is_same(const ModelItem &other) const
  {
    return _model == other._model && _number == other._number;
  }

private:
  nanobind::object _owner;
  const CadModel *_model;
  ItemNumber _number;
};

class PartItem : public ModelItem<PartNumber>
{
public:
  using ModelItem::ModelItem;
  [[nodiscard]] const Part &part() const
  {
    return model().part(number());
  }
};

class FaceItem : public ModelItem<FaceNumber>
{
public:
  using ModelItem::ModelItem;
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return model().faces().get(number());
  }
  [[nodiscard]] std::optional<FileColor> color() const
  {
    return find_shown_color(model(), number());
  }
};

// One outline of a face
class LoopItem
{
public:
  LoopItem(FaceItem face, int rank, TopoDS_Shape wire, const FaceLimits &limits)
      : _face(std::move(face)), _rank(rank), _wire(std::move(wire)), _limits(limits)
  {
  }
  [[nodiscard]] const FaceItem &face() const
  {
    return _face;
  }
  // The Python object of the model
  [[nodiscard]] const nanobind::object &owner() const
  {
    return _face.owner();
  }
  [[nodiscard]] const CadModel &model() const
  {
    return _face.model();
  }
  // Its place among the outlines of the face, from 0 for the outer one
  [[nodiscard]] int rank() const
  {
    return _rank;
  }
  [[nodiscard]] const TopoDS_Shape &wire() const
  {
    return _wire;
  }
  [[nodiscard]] const FaceLimits &limits() const
  {
    return _limits;
  }
  [[nodiscard]] std::size_t hash() const
  {
    return _face.hash() + static_cast<std::size_t>(_rank);
  }
  [[nodiscard]] bool is_same(const LoopItem &other) const
  {
    return _face.is_same(other._face) && _rank == other._rank;
  }

private:
  FaceItem _face;
  int _rank;
  TopoDS_Shape _wire;
  FaceLimits _limits;
};

// Find the edges and vertices of a model without the GIL: a large model has many, and another
// thread can already be finding them.
const Boundaries &load_boundaries(const CadModel &model);

class EdgeItem : public ModelItem<EdgeNumber>
{
public:
  using ModelItem::ModelItem;
  static constexpr char MARK = EDGE_MARK;
  static const EdgeIndex &find_index(const CadModel &model)
  {
    return load_boundaries(model).edges();
  }
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return find_index(model()).get(number());
  }
  [[nodiscard]] std::vector<PartNumber> list_parts() const
  {
    return model().parts_of_edge(number());
  }
};

class VertexItem : public ModelItem<VertexNumber>
{
public:
  using ModelItem::ModelItem;
  static constexpr char MARK = VERTEX_MARK;
  static const VertexIndex &find_index(const CadModel &model)
  {
    return load_boundaries(model).vertices();
  }
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return find_index(model()).get(number());
  }
  [[nodiscard]] std::vector<PartNumber> list_parts() const
  {
    return model().parts_of_vertex(number());
  }
};

class AssemblyItem : public ModelItem<AssemblyNumber>
{
public:
  using ModelItem::ModelItem;
  [[nodiscard]] const Assembly &assembly() const
  {
    return model().file()->assemblies.at(number().index());
  }
  [[nodiscard]] const std::string &key() const
  {
    return model().file()->assembly_keys.get(number());
  }
};

// Several items of a model. It creates each one only when a program reads it, so a
// model with many faces does not need as many Python objects.
template <typename Item> class ItemSequence
{
public:
  using ItemNumber = decltype(std::declval<Item>().number());

  // All those of the model, whose numbers go from 0 to `size`
  ItemSequence(nanobind::object owner, const CadModel &model, std::size_t size)
      : _owner(std::move(owner)), _model(&model), _size(size)
  {
  }
  // Those that have these numbers, in increasing order. The model owns the numbers.
  ItemSequence(nanobind::object owner, const CadModel &model,
               const std::vector<ItemNumber> &numbers)
      : _owner(std::move(owner)), _model(&model), _numbers(&numbers), _size(numbers.size())
  {
  }
  [[nodiscard]] std::size_t size() const
  {
    return _size;
  }
  // Python cannot change a model, so the same numbers of the same model stay equal.
  [[nodiscard]] bool is_same(const ItemSequence &other) const
  {
    if (_model != other._model || _size != other._size)
    {
      return false;
    }
    if (_numbers != nullptr && other._numbers != nullptr)
    {
      return *_numbers == *other._numbers;
    }
    // One of them has all the items. The numbers increase, so the last one tells about the others.
    const std::vector<ItemNumber> *numbers = _numbers != nullptr ? _numbers : other._numbers;
    return numbers == nullptr || numbers->empty() || numbers->back().index() == _size - 1;
  }
  [[nodiscard]] std::size_t hash() const
  {
    const std::size_t first = _size == 0 ? 0 : number(0).index();
    return hash_number(*_model, first) + _size;
  }
  [[nodiscard]] Item get(std::size_t place) const
  {
    return {_owner, *_model, number(place)};
  }
  [[nodiscard]] std::optional<std::size_t> find(const Item &item) const
  {
    if (&item.model() != _model)
    {
      return std::nullopt;
    }
    if (_numbers == nullptr)
    {
      return item.number().index();
    }
    const auto place = std::lower_bound(_numbers->begin(), _numbers->end(), item.number());
    if (place == _numbers->end() || *place != item.number())
    {
      return std::nullopt;
    }
    return static_cast<std::size_t>(place - _numbers->begin());
  }

private:
  [[nodiscard]] ItemNumber number(std::size_t place) const
  {
    return _numbers == nullptr ? ItemNumber::at(place) : _numbers->at(place);
  }

  nanobind::object _owner;
  const CadModel *_model;
  const std::vector<ItemNumber> *_numbers = nullptr;
  std::size_t _size;
};

} // namespace composeui_cad
