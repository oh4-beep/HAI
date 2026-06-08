import math
import random
from typing import List, Dict, Any, Tuple, Optional
import copy

class MCTSNode:
    def __init__(self, state: Dict[str, Any], parent=None, action=None):
        self.state = state  # The current plan (list of patterns and slots)
        self.parent = parent
        self.action = action  # The action that led to this state
        self.children = []
        self.visits = 0
        self.value = 0.0
        self.is_terminal = False
        self.untried_actions = self._get_legal_actions()
        
    def _get_legal_actions(self) -> List[Dict[str, Any]]:
        """
        Generate legal actions from the current state.
        Actions could be:
        1. Swap a pattern with a similar one
        2. Adjust a slot value
        3. Add a missing dependency pattern
        4. Remove an unnecessary pattern
        """
        actions = []
        plan = self.state.get("plan", [])
        
        # In a real implementation, we would query the Forge for similar patterns
        # Here we generate some dummy actions for demonstration
        for i, pattern_id in enumerate(plan):
            # Swap action
            actions.append({"type": "swap", "index": i, "new_pattern": f"{pattern_id}_alt"})
            # Remove action
            actions.append({"type": "remove", "index": i})
            
        # Add action
        actions.append({"type": "add", "pattern": "generic_error_handler"})
        
        return actions
        
    def ucb1(self, exploration_weight: float = 1.414) -> float:
        if self.visits == 0:
            return float('inf')
        
        exploitation = self.value / self.visits
        exploration = exploration_weight * math.sqrt(math.log(self.parent.visits) / self.visits)
        return exploitation + exploration

class MCTSRefiner:
    def __init__(self, evaluator, num_simulations: int = 50, max_depth: int = 10):
        self.evaluator = evaluator
        self.num_simulations = num_simulations
        self.max_depth = max_depth
        
    def refine(self, initial_state: Dict[str, Any]) -> Dict[str, Any]:
        """
        Run MCTS to refine the plan.
        Returns the best found state.
        """
        root = MCTSNode(state=initial_state)
        best_state = initial_state
        best_score = self.evaluator.evaluate(initial_state)
        
        if best_score >= 1.0:
            return best_state
            
        for _ in range(self.num_simulations):
            node = self._tree_policy(root)
            reward, final_state = self._default_policy(node)
            self._backpropagate(node, reward)
            
            if reward > best_score:
                best_score = reward
                best_state = final_state
                
            if best_score >= 1.0:
                break
                
        return best_state
        
    def _tree_policy(self, node: MCTSNode) -> MCTSNode:
        """Select or expand a node."""
        while not node.is_terminal:
            if node.untried_actions:
                return self._expand(node)
            else:
                if not node.children:
                    node.is_terminal = True
                    return node
                # Select best child using UCB1
                node = max(node.children, key=lambda c: c.ucb1())
        return node
        
    def _expand(self, node: MCTSNode) -> MCTSNode:
        """Expand the node by trying an untried action."""
        action = node.untried_actions.pop(random.randrange(len(node.untried_actions)))
        next_state = self._apply_action(node.state, action)
        child = MCTSNode(state=next_state, parent=node, action=action)
        node.children.append(child)
        return child
        
    def _default_policy(self, node: MCTSNode) -> Tuple[float, Dict[str, Any]]:
        """Simulate from the node to a terminal state and return the reward."""
        current_state = copy.deepcopy(node.state)
        depth = 0
        
        while depth < self.max_depth:
            score = self.evaluator.evaluate(current_state)
            if score >= 1.0:
                return score, current_state
                
            # Random action
            dummy_node = MCTSNode(state=current_state)
            actions = dummy_node.untried_actions
            if not actions:
                break
                
            action = random.choice(actions)
            current_state = self._apply_action(current_state, action)
            depth += 1
            
        final_score = self.evaluator.evaluate(current_state)
        return final_score, current_state
        
    def _backpropagate(self, node: MCTSNode, reward: float):
        """Backpropagate the reward up the tree."""
        while node is not None:
            node.visits += 1
            node.value += reward
            node = node.parent
            
    def _apply_action(self, state: Dict[str, Any], action: Dict[str, Any]) -> Dict[str, Any]:
        """Apply an action to the state to generate a new state."""
        new_state = copy.deepcopy(state)
        plan = new_state.get("plan", [])
        
        if action["type"] == "swap":
            if 0 <= action["index"] < len(plan):
                plan[action["index"]] = action["new_pattern"]
        elif action["type"] == "remove":
            if 0 <= action["index"] < len(plan):
                plan.pop(action["index"])
        elif action["type"] == "add":
            plan.append(action["pattern"])
            
        new_state["plan"] = plan
        return new_state
