#pragma once

#include "model/model_keys.h"
#include "model/number.h"

#include <memory>
#include <utility>
#include <vector>

namespace composeui_cad
{

// What the parts, faces, edges, or vertices of a model became in a later one. An item can have no
// link, or several, in each direction.
template <typename ItemNumber> class ItemLinks
{
public:
  // The number of an item in the earlier model, then in the later one
  using Entries = std::vector<Entry<ItemNumber, ItemNumber>>;

  explicit ItemLinks(Entries entries);
  // In increasing order
  [[nodiscard]] std::vector<ItemNumber> find_next(ItemNumber earlier) const
  {
    return find_values(_next, earlier);
  }
  [[nodiscard]] std::vector<ItemNumber> find_previous(ItemNumber later) const
  {
    return find_values(_previous, later);
  }
  // These links, then those of `next`, as one step
  [[nodiscard]] ItemLinks join(const ItemLinks &next) const;

private:
  // Both are sorted, so that a search is fast in each direction.
  Entries _next;
  Entries _previous;
};

// These entries, with what their items became in the later model
template <typename Key, typename ItemNumber>
std::vector<Entry<Key, ItemNumber>> follow_entries(
    const std::vector<Entry<Key, ItemNumber>> &entries, const ItemLinks<ItemNumber> &links);

extern template std::vector<Entry<FaceOrigin, FaceNumber>> follow_entries(
    const std::vector<Entry<FaceOrigin, FaceNumber>> &, const ItemLinks<FaceNumber> &);
extern template std::vector<Entry<BoundaryOrigin, EdgeNumber>> follow_entries(
    const std::vector<Entry<BoundaryOrigin, EdgeNumber>> &, const ItemLinks<EdgeNumber> &);
extern template std::vector<Entry<BoundaryOrigin, VertexNumber>> follow_entries(
    const std::vector<Entry<BoundaryOrigin, VertexNumber>> &, const ItemLinks<VertexNumber> &);

extern template class ItemLinks<PartNumber>;
extern template class ItemLinks<FaceNumber>;
extern template class ItemLinks<EdgeNumber>;
extern template class ItemLinks<VertexNumber>;

// The links of all the items of a model
struct ModelLinks
{
  ItemLinks<PartNumber> parts;
  ItemLinks<FaceNumber> faces;
  ItemLinks<EdgeNumber> edges;
  ItemLinks<VertexNumber> vertices;
};

// The earlier models that a model comes from, by one operation after the other, and the links
// between them. It does not keep these models alive. Nothing changes it, so several threads can
// read it.
class ModelHistory
{
public:
  // For a model that comes from a file
  ModelHistory() = default;
  // The history of the model that an operation made from the one that has this history
  //
  // An item keeps its model alive, so nobody can search from a model that is gone, or in it. The
  // links that go through it become one step. An app that changes its model for a long time then
  // keeps links only for the models that it also keeps. A model that stays keeps its steps until
  // its end: nothing changes them, so the next models join them.
  [[nodiscard]] ModelHistory add(std::shared_ptr<const ModelLinks> links) const;
  // Whether one of the two models comes from the other, or they are the same
  [[nodiscard]] bool is_related(const ModelHistory &other) const
  {
    return _mark == other._mark || find_step(other) != _steps.end() ||
           other.find_step(*this) != other._steps.end();
  }
  // What an item of another model is in this one, in increasing order. The other model can be an
  // earlier or a later one. It throws `std::invalid_argument` if the models are not related.
  template <typename ItemNumber>
  [[nodiscard]] std::vector<ItemNumber> find(const ModelHistory &other, ItemNumber number) const;

private:
  // Only its address counts: it identifies a model, also after the model moves in memory.
  struct Mark
  {
  };
  // From an earlier model to the one of the next step, or to this model for the last step
  struct Step
  {
    std::weak_ptr<const Mark> model;
    std::shared_ptr<const ModelLinks> links;
  };

  // The step that starts from this model, or the end if it is not an earlier one
  [[nodiscard]] std::vector<Step>::const_iterator find_step(const ModelHistory &earlier) const;

  std::shared_ptr<const Mark> _mark = std::make_shared<const Mark>();
  // From the earliest model
  std::vector<Step> _steps;
};

extern template std::vector<PartNumber> ModelHistory::find(const ModelHistory &, PartNumber) const;
extern template std::vector<FaceNumber> ModelHistory::find(const ModelHistory &, FaceNumber) const;
extern template std::vector<EdgeNumber> ModelHistory::find(const ModelHistory &, EdgeNumber) const;
extern template std::vector<VertexNumber> ModelHistory::find(const ModelHistory &,
                                                             VertexNumber) const;

// Throw the error of `ModelHistory::find` if the two models are not related.
void check_related(const ModelHistory &first, const ModelHistory &second);

} // namespace composeui_cad
