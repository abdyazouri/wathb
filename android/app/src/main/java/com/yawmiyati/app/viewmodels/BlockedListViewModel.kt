package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.BlockResponse
import com.yawmiyati.app.data.moderation.ModerationRepository
import com.yawmiyati.app.data.moderation.ModerationResult
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed class BlockedUiState {
    object Loading : BlockedUiState()
    object Empty : BlockedUiState()
    data class Success(val blocks: List<BlockResponse>) : BlockedUiState()
    data class Error(val message: String) : BlockedUiState()
}

sealed interface UnblockState {
    object Idle : UnblockState
    object Loading : UnblockState
    object Done : UnblockState
    data class Error(val message: String) : UnblockState
}

/** «حسابي ← المحظورون» for a worker or a business. */
class BlockedListViewModel(
    private val repository: ModerationRepository = ModerationRepository()
) : ViewModel() {

    private val _uiState = MutableStateFlow<BlockedUiState>(BlockedUiState.Loading)
    val uiState: StateFlow<BlockedUiState> = _uiState

    private val _unblockState = MutableStateFlow<UnblockState>(UnblockState.Idle)
    val unblockState: StateFlow<UnblockState> = _unblockState

    init { load() }

    fun load() {
        viewModelScope.launch {
            _uiState.value = BlockedUiState.Loading
            _uiState.value = when (val r = repository.listBlocks()) {
                is ModerationResult.Success -> if (r.data.isEmpty()) BlockedUiState.Empty else BlockedUiState.Success(r.data)
                is ModerationResult.Error -> BlockedUiState.Error(r.message)
            }
        }
    }

    fun unblock(blockId: String) {
        if (_unblockState.value is UnblockState.Loading) return
        _unblockState.value = UnblockState.Loading
        viewModelScope.launch {
            _unblockState.value = when (val r = repository.unblock(blockId)) {
                is ModerationResult.Success -> {
                    val left = (_uiState.value as? BlockedUiState.Success)?.blocks.orEmpty().filter { it.id != blockId }
                    _uiState.value = if (left.isEmpty()) BlockedUiState.Empty else BlockedUiState.Success(left)
                    UnblockState.Done
                }
                is ModerationResult.Error -> UnblockState.Error(r.message)
            }
        }
    }

    fun resetUnblockState() { _unblockState.value = UnblockState.Idle }
}
