"""
The behaviour rules of the resident groups.

This file defines what a group does during a step. Edit these functions to change its
decisions. ResidentGroup in agents.py calls one function per rule. The model in model.py
calls the rules in the order shown below during each step.


What is in this file, from top to bottom
----------------------------------------
find_nearest_point()  Returns the nearest water point within walking distance.
choose_water_point()  The group uses home water and walks to its known point if it needs more.
collect_water()       The group takes water at the point and forgets the point if it was empty.
learn_from_contacts() A group without a known point learns about one from a social contact.
observe_city()        The municipality records the share of groups without a known point.

The rules are deliberately naive. A group knows one point and accepts every contact
report. It cannot see queues and forgets a point after one visit without water.

Each function receives the group as group. The attribute group.model refers to the shared
model. Lines that use Mesa have comments starting with "Mesa:".
"""

EPS = 1e-6

def find_nearest_point(point_distances_m):
    """Return the nearest point from {point: metres}, or None if the dictionary is empty."""
    nearest_point = None
    shortest_distance_m = None
    for point_name in point_distances_m:
        distance_m = point_distances_m[point_name]
        # This point is closer.
        if shortest_distance_m is None or distance_m < shortest_distance_m:
            shortest_distance_m = distance_m
            nearest_point = point_name
    return nearest_point


def choose_water_point(group):
    """Use stored and current home supply first, then visit a known point if needed."""
    group.move_to(group.home_cell)  # Mesa: The group starts every step at home.

    # Water need is people * litres per person per day * hours / 24.
    # For example, 10 people need 10 * 15 * 6 / 24 = 37.5 litres in a six-hour step.
    group.water_need_litres = (
        group.population
        # Mesa: group.model gives access to the shared model.
        * group.model.water_need_litres_per_person_per_day
        * group.model.time_step_hours
        / 24
    )
    # Convert the home junction's supply fraction into a flow rate for this group.
    # Home flow during this step is available to meet this step's need.
    group.home_flow_litres_per_hour = (
        group.model.infrastructure.home_supply_fraction[group.home_junction]
        * group.water_need_litres
        / group.model.time_step_hours
    )
    home_supply_this_step = (
        group.home_flow_litres_per_hour * group.model.time_step_hours
    )
    home_water_available = group.water_at_home_litres + home_supply_this_step
    group.home_water_litres = min(group.water_need_litres, home_water_available)
    group.unmet_water_litres = group.water_need_litres - group.home_water_litres
    group.collected_water_litres = 0.0  # The group clears the previous step's visit.
    group.water_consumption_litres = 0.0
    group.received_water = False
    group.chosen_water_point = None

    # If the group still needs water, it walks to its known point within this step.
    # Amounts below 0.000001 litres count as zero because they result from rounding.
    if group.unmet_water_litres > 0.000001 and group.known_water_point is not None:
        group.chosen_water_point = group.known_water_point
        # Mesa: The group moves to the water point.
        group.move_to(group.model.water_space[group.chosen_water_point])


def collect_water(group):
    """Collect the water still needed, up to the amount left at the chosen point."""
    if group.chosen_water_point is None:  # A group staying home does not collect water at a point.
        return

    point_name = group.chosen_water_point
    # The point records all requested water, even if requests exceed its supply.
    # This total resets to zero each step and appears in the water-point figure.
    group.model.requested_water_litres[point_name] += group.unmet_water_litres

    # The group collects the water it still needs, up to the amount left at the point.
    # For example, min(15, 8) = 8 litres. Groups collect in a random order. If the point is
    # overcrowded, groups later in the order may get no water.
    group.collected_water_litres = min(
        group.unmet_water_litres, group.model.remaining_water_litres[point_name]
    )
    # Collection reduces both the water left at the point and the group's unmet need.
    group.model.remaining_water_litres[point_name] -= group.collected_water_litres
    group.unmet_water_litres -= group.collected_water_litres

    # After an empty visit, the group forgets the point. It stays home until a contact
    # reports another point.
    if group.collected_water_litres <= 0.000001:
        group.known_water_point = None


def update_water_at_home(group):
    """Apply household inflow, collected water and actual consumption to stored water."""
    group.water_consumption_litres = (
        group.home_water_litres + group.collected_water_litres
    )
    group.water_at_home_litres = max(
        0.0,
        group.water_at_home_litres
        + group.collected_water_litres
        + group.home_flow_litres_per_hour * group.model.time_step_hours
        - group.water_consumption_litres,
    )


def learn_from_contacts(group):
    """Let a group without a known point learn about one from a social contact."""
    # A group with a known point does not ask contacts for another.
    if group.known_water_point is not None:
        return

    # Each contact reports where it collected water in the last step. A group cannot
    # pass on a newly learned point in the same exchange because it has not visited it.
    reported_points = []
    for contact in group.contacts:
        # The contact collected water in the last step.
        if contact.collected_water_litres > 0.000001:
            point_name = contact.chosen_water_point
            if point_name in group.reachable_point_distances_m:  # The group can walk there.
                reported_points.append(point_name)

    # The group accepts one randomly chosen report, without information about queues.
    # Two reports of the same point make it twice as likely to be chosen as one report.
    if len(reported_points) > 0:
        # Mesa: group.random uses the model's random-number generator. The seed therefore
        # determines this choice.
        group.known_water_point = group.random.choice(reported_points)


def finish_visit(group):
    """Update consumption, storage and known water point."""

    EPS = 1e-6

    # RS5: Remember or forget the water point
    if group.received_this_tick_litres > EPS:
        group.known_water_point = group.chosen_water_point

    elif group.requested_water_litres > EPS:
        group.known_water_point = None

    # RS6: Total water collected during this tick
    group.collected_water_litres = (
        group.received_this_tick_litres
    )

    # RS6: Total water available for consumption
    available_water = (
        group.home_water_litres
        + group.stored_water_litres
        + group.collected_water_litres
    )

    # RS6: Calculate actual consumption
    group.consumed_water_litres = min(
        group.water_need_litres,
        available_water
    )

    # RS6: Calculate unmet water need
    group.unmet_water_litres = (
        group.water_need_litres
        - group.consumed_water_litres
    )

    # RS6: Update stored water
    group.stored_water_litres = min(
        group.storage_capacity_litres,
        max(
            0.0,
            available_water - group.consumed_water_litres
        )
    )

    group.move_to(group.home_cell)


def check_home_water(group):
    """Check home water and decide whether to visit a water point."""

    group.move_to(group.home_cell)

    # RS1: Calculate water need for this tick
    group.water_need_litres = (
        group.population
        * group.model.water_need_litres_per_person_per_day
        * group.model.time_step_hours / 24
    )

    # RS1: Calculate water received through pipes
    group.home_water_litres = (
        group.water_need_litres
        * group.model.infrastructure.home_supply_fraction[
            group.home_junction
        ]
    )

    # Reset values for the new tick
    group.collected_water_litres = 0.0
    group.consumed_water_litres = 0.0
    group.received_this_tick_litres = 0.0
    group.requested_water_litres = 0.0
    group.allowed_water_litres = 0.0
    group.remaining_request_litres = 0.0
    group.attempted_water_points = set()
    group.chosen_water_point = None

    # R1: Check whether water at home is sufficient
    water_at_home = (
        group.home_water_litres
        + group.stored_water_litres
    )

    if water_at_home >= group.water_need_litres:
        return  # Stay home

    # RS2: Visit the known water point
    if group.known_water_point is not None:
        group.chosen_water_point = group.known_water_point

        group.move_to(
            group.model.water_space[group.chosen_water_point]
        )

        # RS3: Request water
        group.request_water()


def request_water(group):
    """Request water at the chosen point."""

    point = group.chosen_water_point

    if point is None:
        return

    # Check that the point is reachable
    if point not in group.reachable_point_distances_m:
        return

    # RS3: Request 20 L per person
    group.requested_water_litres = (
        group.population * 20
    )

    # Record water requested at this point
    group.model.requested_water_litres[point] += (
        group.requested_water_litres
    )

    # Join the distributor's queue
    distributor = group.model.distributors[point]
    distributor.queue.append(group)


def start_distributor_tick(distributor, flow):
    """S1: Read current flow and clear per-tick state."""

    distributor.current_flow_litres_per_hour = max(0.0, flow)

    # Record the first positive flow for Policy 2
    if (
        distributor.initial_flow_litres_per_hour is None
        and distributor.current_flow_litres_per_hour > EPS
    ):
        distributor.initial_flow_litres_per_hour = (
            distributor.current_flow_litres_per_hour
        )

    # Available water = current flow * hours per tick
    distributor.available_water_litres = (
        distributor.current_flow_litres_per_hour
        * distributor.model.time_step_hours
    )
    distributor.remaining_water_litres = distributor.available_water_litres

    # Keep the existing model's water balances updated
    point = distributor.water_point
    distributor.model.available_water_litres[point] = distributor.available_water_litres
    distributor.model.remaining_water_litres[point] = distributor.remaining_water_litres

    # Reset values for the new tick
    distributor.queue.clear()
    distributor.incoming_requests.clear()
    distributor.unserved_groups.clear()

    distributor.people_in_queue = 0.0
    distributor.people_accommodated = 0.0
    distributor.total_requested_water_litres = 0.0
    distributor.total_allowed_water_litres = 0.0
    distributor.unmet_demand_litres = 0.0


def prepare_queue(distributor):
    """S1/S2: Calculate demand and apply municipal policy."""

    model = distributor.model

    # Random queue order, representing arrival order
    model.random.shuffle(distributor.queue)

    distributor.people_in_queue = sum(
        group.population for group in distributor.queue
    )

    distributor.total_requested_water_litres = sum(
        group.requested_water_litres
        for group in distributor.queue
    )

    # S2: Determine permitted water per person
    if model.distribution_policy == 1:
        limit = 20.0

    elif model.distribution_policy == 2:
        initial_flow = distributor.initial_flow_litres_per_hour

        if initial_flow is None:
            limit = 0.0
        else:
            matches = [
                allowed
                for lower, upper, allowed in model.flow_allocation_table
                if lower <= initial_flow < upper
            ]

            if len(matches) != 1:
                raise ValueError(
                    "Flow table must match exactly one interval "
                    f"for {initial_flow} L/hour"
                )

            limit = matches[0]

    else:
        raise ValueError("distribution_policy must be 1 or 2")

    distributor.collection_limit_litres_per_person = limit

    # Calculate permitted water for each group
    for group in distributor.queue:
        group.allowed_water_litres = group.population * limit

    distributor.total_allowed_water_litres = (
        distributor.people_in_queue * limit
    )


def allocate_group(distributor, group):
    """S3/S5: Allocate water and update balances."""

    still_allowed = max(
        0.0,
        group.allowed_water_litres - group.received_this_tick_litres
    )

    amount = min(
        still_allowed,
        distributor.remaining_water_litres
    )

    # Update water remaining at the point
    distributor.remaining_water_litres -= amount

    # Update water received by the group
    group.received_this_tick_litres += amount

    # Update remaining permitted request
    group.remaining_request_litres = max(
        0.0,
        group.allowed_water_litres - group.received_this_tick_litres
    )

    # Synchronize with existing model
    distributor.model.remaining_water_litres[
        distributor.water_point
    ] = distributor.remaining_water_litres

    return amount


def allocate_locally(distributor):
    """Allocate local water, optionally prioritizing elderly groups."""

    # D1: Check whether enough water is available
    shortage = (
        distributor.available_water_litres + EPS
        < distributor.total_allowed_water_litres
    )

    order = distributor.queue

    # D4: Prioritize elderly groups if required
    if shortage and distributor.model.prioritise_elderly:
        order = (
            [g for g in order if g.profile == "elderly"]
            + [g for g in order if g.profile != "elderly"]
        )

    # S4: Calculate population-equivalent capacity
    if shortage and distributor.collection_limit_litres_per_person > EPS:
        distributor.people_accommodated = (
            distributor.available_water_litres
            / distributor.collection_limit_litres_per_person
        )

    # S3: Allocate water
    for group in order:
        allocate_group(distributor, group)

    # S5: Identify groups not fully served
    distributor.unserved_groups = [
        g for g in order
        if g.remaining_request_litres > EPS
    ]

    distributor.unmet_demand_litres = sum(
        g.remaining_request_litres
        for g in distributor.unserved_groups
    )


def accept_group(distributor, group):
    """Accept an incoming group only if its full remainder fits."""

    needed = max(
        0.0,
        group.allowed_water_litres
        - group.received_this_tick_litres
    )

    if needed <= EPS:
        return False

    if distributor.remaining_water_litres + EPS < needed:
        return False

    allocated = allocate_group(distributor, group)

    return allocated + EPS >= needed


def redirect_unserved(distributor):
    """Redirect unserved groups to reachable points with spare water."""

    model = distributor.model

    for group in distributor.unserved_groups:

        if group.remaining_request_litres <= EPS:
            continue

        # Remember the original water point
        group.attempted_water_points.add(distributor.water_point)

        # S6: Check alternative points from nearest to farthest
        candidates = sorted(
            group.reachable_point_distances_m,
            key=group.reachable_point_distances_m.get
        )

        for point in candidates:

            # D6: Do not try the same point twice
            if point in group.attempted_water_points:
                continue

            group.attempted_water_points.add(point)

            if point not in model.distributors:
                continue

            other = model.distributors[point]

            # D5: Calculate remaining request under
            # the receiving distributor's policy
            needed = max(
                0.0,
                group.population
                * other.collection_limit_litres_per_person
                - group.received_this_tick_litres
            )

            # D5: Check that the entire remaining amount fits
            if needed <= EPS:
                continue

            if other.remaining_water_litres + EPS < needed:
                continue

            # S6: Redirect the group
            group.chosen_water_point = point
            group.allowed_water_litres = (
                group.population
                * other.collection_limit_litres_per_person
            )
            group.remaining_request_litres = needed

            group.move_to(model.water_space[point])
            group.request_water()

            # D3: Receiving distributor accepts the group
            other.incoming_requests.append(group)
            other.people_in_queue += group.population
            other.total_requested_water_litres += (
                group.requested_water_litres
            )
            other.total_allowed_water_litres += (
                group.allowed_water_litres
            )

            if not other.accept_group(group):
                raise RuntimeError(
                    "Confirmed redirection could not be fulfilled"
                )

            model.redirected_groups_this_tick += 1
            break

    # Update unserved demand after cooperation
    distributor.unserved_groups = [
        g for g in distributor.unserved_groups
        if g.remaining_request_litres > EPS
    ]

    distributor.unmet_demand_litres = sum(
        g.remaining_request_litres
        for g in distributor.unserved_groups
    )


def observe_city(municipality):
    """Let the municipality record the percentage of groups without a known water point."""
    # The model calculates this percentage just before the municipality observes it.
    # Recording the observation does not change the run.
    municipality.observed_groups_without_point_percent = (
        municipality.model.groups_without_point_percent
    )

