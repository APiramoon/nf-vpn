//go:build windows && 386

package main

// INTERNET_PER_CONN_OPTIONW / INTERNET_PER_CONN_OPTION_LISTW on 32-bit Windows
type perConnOpt struct {
	Option uint32
	Value  uintptr
	_      uint32
}

type perConnList struct {
	Size  uint32
	Conn  uintptr
	Count uint32
	Err   uint32
	Opts  uintptr
}

const jobInfoSize = 112 // JOBOBJECT_EXTENDED_LIMIT_INFORMATION
